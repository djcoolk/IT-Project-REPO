from datetime import timedelta
import json

from django.contrib import messages
from django.contrib.auth import (
    authenticate,
    get_user_model,
    login as auth_login,
    logout,
)
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.db.models import Prefetch
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from .chatbot import (
    ChatbotUnavailable,
    InvalidSelection,
    discover_models,
    generate_reply,
)
from .forms import *
from .models import *
from .utils import *

User = get_user_model()


def is_counsellor(user):
    """Return True only for authenticated users with the counsellor role."""
    return bool(
        user.is_authenticated
        and user.role_id
        and getattr(user.role, 'role_name', '') == 'counsellor'
    )

def chatbot_response(request):
    if request.method != 'POST':
        return JsonResponse({'response': 'Invalid request.'}, status=400)

    try:
        data = json.loads(request.body)
    except (ValueError, TypeError):
        return JsonResponse({'response': 'Invalid request.'}, status=400)

    if not isinstance(data, dict):
        return JsonResponse({'response': 'Invalid request.'}, status=400)

    user_input = data.get('message')
    if not isinstance(user_input, str) or not user_input.strip():
        return JsonResponse({'response': 'Please enter a message.'}, status=400)
    user_input = user_input.strip()

    selection = data.get('model') or 'auto'
    if not isinstance(selection, str):
        return JsonResponse({'response': 'That model is not available.'}, status=400)

    history = list(request.session.get('conversation_history', []))
    try:
        result, model_used = generate_reply(selection, history, user_input)
    except InvalidSelection:
        return JsonResponse(
            {'response': 'That model is not available. Please pick another.'},
            status=400,
        )
    except ChatbotUnavailable:
        return JsonResponse(
            {
                'response': (
                    'No chatbot model is available right now. Please start your '
                    'local model or try again later.'
                )
            }
        )

    history.append({'user': user_input, 'bot': result})
    request.session['conversation_history'] = history
    request.session['chatbot_model'] = selection
    request.session.modified = True

    if request.user.is_authenticated:
        ChatbotLog.objects.create(
            user=request.user,
            input_message=user_input,
            response_message=result,
            model_used=model_used,
        )

    return JsonResponse({'response': result, 'model': model_used})


def chatbot_models(request):
    refresh = request.GET.get('refresh') == '1'
    return JsonResponse({'models': discover_models(use_cache=not refresh)})


def chatbot_page(request):
    conversation_history = request.session.get('conversation_history', [])
    models = discover_models()
    selected_model = request.session.get('chatbot_model', 'auto')
    valid_ids = {item['id'] for item in models}
    if selected_model != 'auto' and selected_model not in valid_ids:
        selected_model = 'auto'
    return render(request, 'chatbot.html', {
        'conversation_history': conversation_history,
        'chatbot_models': models,
        'selected_model': selected_model,
    })

@login_required(login_url='login')
def home(request):
    if is_counsellor(request.user):
        return redirect('counsellor_home')
    else:

        today = timezone.localtime().date()
        start_of_week = today - timedelta(days=today.weekday())
        days_of_week = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

        if request.method == 'POST':
            mood_value = request.POST.get('mood_value')
            try:
                mood = int(mood_value)
            except (TypeError, ValueError):
                mood = None

            if mood is None or not 1 <= mood <= 5:
                messages.error(request, 'Please choose a mood between 1 and 5.')
                return redirect('home')

            now = timezone.now()
            period, period_start, period_end = mood_period_bounds(now)
            if period is None:
                messages.error(request, 'Invalid time period.')
            elif MoodTracking.objects.filter(
                user=request.user,
                timestamp__gte=period_start,
                timestamp__lt=period_end,
            ).exists():
                messages.warning(request, 'You have already tracked your mood for this time period.')
            else:
                MoodTracking.objects.create(user=request.user, mood=mood)
                messages.success(request, 'Mood tracked successfully.')
            return redirect('home')

        mood_entries = MoodTracking.objects.filter(
            user=request.user,
            timestamp__date__gte=start_of_week,
            timestamp__date__lte=today
        ).order_by('timestamp')

        mood_data = {day: {'morning': None, 'afternoon': None, 'evening': None} for day in days_of_week}

        mood_colors = {
            1: "#FF4D4D",  # Very sad - Red
            2: "#FFA500",  # Sad - Orange
            3: "#FFFF00",  # Neutral - Yellow
            4: "#9ACD32",  # Happy - Light green
            5: "#32CD32",  # Very happy - Green
        }

        day_names = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']

        for entry in mood_entries:
            local_dt = timezone.localtime(entry.timestamp)
            day_name = day_names[local_dt.weekday()]
            period = mood_period_for_hour(local_dt.hour)

            if period is None or day_name not in mood_data:
                continue

            if mood_data[day_name][period] is None:
                mood_data[day_name][period] = {
                    'mood': entry.mood,
                    'color': mood_colors.get(entry.mood, '#FFFFFF'),
                }

        return render(request, 'home.html', {'mood_data': mood_data, 'days_of_week': days_of_week})

@login_required
def counsellor_home(request):
    if not is_counsellor(request.user):
        return redirect('home')

    counsellor_profile = getattr(request.user, 'counsellorprofile', None)
    if counsellor_profile is None:
        messages.error(request, 'Counsellor profile not found.')
        return redirect('home')

    bookings = Booking.objects.filter(
        availability__counsellor=counsellor_profile, status="pending"
    ).order_by('date')

    return render(request, 'counsellor_home.html', {
        'user': request.user,
        'bookings': bookings,
    })

def login(request):
    if request.method == 'POST':
        form = login_form(request.POST)
        if form.is_valid():
            email = form.cleaned_data['email']
            password = form.cleaned_data['password']
            user = authenticate(request, email=email, password=password)
            if user is not None:
                streak_counter(user)
                auth_login(request, user)  # Log the user in
                messages.success(request, 'log in successful.')
                next_url = request.POST.get('next') or request.GET.get('next')
                if next_url and url_has_allowed_host_and_scheme(
                    next_url,
                    allowed_hosts={request.get_host()},
                    require_https=request.is_secure(),
                ):
                    return redirect(next_url)
                return redirect('home')  # Redirect to home after successful login
            else:
                # error message
                form.add_error(None, 'Invalid username or password')
    else:
        form = login_form()
    return render(request, 'login.html', {'form': form})

def register(request):
    step = request.GET.get('step') or '1'
    form = None

    # Step 1: email, password, role
    if step == '1':
        form = register_form(request.POST or None)
        if request.method == 'POST' and form.is_valid():
            email = form.cleaned_data['email']
            password = form.cleaned_data['password1']
            role = form.cleaned_data['role']

            if User.objects.filter(email=email).exists():
                messages.error(request, "An account with this email already exists.")
                return redirect('/register/?step=1')

            request.session['email'] = email
            request.session['password_hash'] = make_password(password)
            request.session['role'] = 2 if role else 1
            return redirect('/register/?step=2')

    # Step 2: first and last name
    elif step == '2':
        if not request.session.get('email'):
            return redirect('/register/?step=1')
        form = user_details_form(request.POST or None)
        if request.method == 'POST' and form.is_valid():
            request.session['first_name'] = form.cleaned_data['first_name']
            request.session['last_name'] = form.cleaned_data['last_name']
            return redirect('/register/?step=3')

    # Step 3: optional location and bio (profile picture is set later in profile settings)
    elif step == '3':
        if not request.session.get('email') or not request.session.get('first_name'):
            return redirect('/register/?step=1')
        form = extra_details_form(request.POST or None)
        if request.method == 'POST' and form.is_valid():
            request.session['location'] = form.cleaned_data['location']
            request.session['bio'] = form.cleaned_data['bio']
            if request.session.get('role') == 2:
                return redirect('/register/?step=4')
            return redirect('/register/?step=complete')

    # Step 4: counsellor details (counsellors only)
    elif step == '4':
        if request.session.get('role') != 2:
            return redirect('/register/?step=1')
        form = register_counsellor_form(request.POST or None)
        if request.method == 'POST' and form.is_valid():
            request.session['specialization'] = form.cleaned_data['specialization']
            request.session['qualification'] = form.cleaned_data['qualification']
            request.session['experience_years'] = form.cleaned_data['experience_years']
            request.session['counsellor_bio'] = form.cleaned_data['bio']
            return redirect('/register/?step=complete')

    # Final step: create the user from session data
    elif step == 'complete':
        if not request.session.get('email') or not request.session.get('password_hash'):
            messages.error(request, "Your registration session expired. Please start again.")
            return redirect('/register/?step=1')

        try:
            role_id = request.session.get('role', 1)
            user = User(
                email=request.session['email'],
                first_name=request.session.get('first_name'),
                last_name=request.session.get('last_name'),
                bio=request.session.get('bio'),
                location=request.session.get('location'),
            )
            user.password = request.session['password_hash']
            user.role = Role.objects.get(role_id=role_id)
            user.save()

            if role_id == 2:
                CounsellorProfile.objects.create(
                    user=user,
                    specialization=request.session.get('specialization'),
                    qualification=request.session.get('qualification'),
                    experience_years=request.session.get('experience_years'),
                    bio=request.session.get('counsellor_bio'),
                )

            streak_counter(user)
            auth_login(
                request,
                user,
                backend='django.contrib.auth.backends.ModelBackend',
            )
            messages.success(request, "Registration successful!")

            for key in [
                'email', 'password_hash', 'first_name', 'last_name', 'bio',
                'location', 'specialization', 'qualification',
                'experience_years', 'counsellor_bio', 'availability', 'role',
            ]:
                request.session.pop(key, None)

            return redirect('home')
        except Exception as e:
            messages.error(request, f"An error occurred: {e}")
            return redirect('/register/?step=1')

    return render(request, 'register.html', {'form': form, 'step': step})

@login_required
def logout_view(request):
    logout(request)
    messages.success(request, 'You have been logged out successfully.')
    return redirect('login')

@login_required
def user_details(request):
    form = SaveUserDetails(instance=request.user)

    if request.method == 'POST':
        form = SaveUserDetails(request.POST, request.FILES, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request,'Details saved successfully.')
            return redirect('home')

    context = {
        'form': form
    }
    return render(request, 'user_details.html', context)

@login_required
def video_call(request):
    return render(request, 'video_call.html')

@login_required
def professionals(request):
    today = timezone.localdate()
    counsellors = CounsellorProfile.objects.select_related('user').prefetch_related(
        Prefetch(
            'availability',
            queryset=CounsellorAvailability.objects.filter(
                date__gte=today
            ).order_by('date', 'start_time'),
            to_attr='upcoming_availability',
        )
    )
    return render(request, 'professionals.html', {'counsellors': counsellors})


@login_required
def view_bookings(request):
    bookings = (
        Booking.objects.filter(user=request.user, status='pending')
        .select_related('availability__counsellor__user')
        .order_by('date')
    )
    counsellors = CounsellorProfile.objects.select_related('user')

    counsellor_id = request.GET.get('counsellor_id', '')
    if counsellor_id:
        bookings = bookings.filter(availability__counsellor_id=counsellor_id)

    sort_by = request.GET.get('sort_by', 'asc')
    if sort_by == 'desc':
        bookings = bookings.order_by('-date')
    else:
        sort_by = 'asc'
        bookings = bookings.order_by('date')

    if request.method == 'POST':
        booking_id = request.POST.get('booking_id')
        if booking_id:
            with transaction.atomic():
                booking = get_object_or_404(
                    Booking.objects.select_for_update(),
                    booking_id=booking_id,
                    user=request.user,
                    status='pending',
                )
                booking.status = 'canceled'
                booking.save(update_fields=['status'])

                availability = booking.availability
                availability.is_available = True
                availability.save(update_fields=['is_available'])

            messages.success(request, 'Booking canceled successfully.')
            return redirect('view_bookings')

    return render(request, 'view_bookings.html', {
        'bookings': bookings,
        'counsellors': counsellors,
        'selected_counsellor': str(counsellor_id or ''),
        'sort_by': sort_by,
    })


@login_required
def user_rebook(request, booking_id):
    booking = get_object_or_404(
        Booking.objects.select_related('availability__counsellor'),
        booking_id=booking_id,
        user=request.user,
    )
    counsellor = booking.availability.counsellor
    today = timezone.localdate()
    available_slots = (
        CounsellorAvailability.objects.filter(
            counsellor=counsellor, is_available=True, date__gte=today
        )
        .exclude(availability=booking.availability_id)
        .order_by('date', 'start_time')
    )

    if request.method == 'POST':
        new_availability_id = request.POST.get('new_availability')
        with transaction.atomic():
            booking = get_object_or_404(
                Booking.objects.select_for_update(),
                booking_id=booking_id,
                user=request.user,
            )
            try:
                new_slot = CounsellorAvailability.objects.select_for_update().get(
                    availability=new_availability_id,
                    counsellor=counsellor,
                    is_available=True,
                    date__gte=today,
                )
            except (CounsellorAvailability.DoesNotExist, ValueError, TypeError):
                messages.error(request, "Please choose an available slot.")
                return redirect('user_rebook', booking_id=booking_id)

            old_slot = booking.availability
            old_slot.is_available = True
            old_slot.save(update_fields=['is_available'])

            booking.availability = new_slot
            booking.date = new_slot.date
            booking.status = 'pending'
            booking.save()

            new_slot.is_available = False
            new_slot.save(update_fields=['is_available'])

        messages.success(request, "Booking successfully rebooked.")
        return redirect('view_bookings')

    return render(request, 'user_rebook.html', {
        'booking': booking,
        'available_slots': available_slots,
    })


@login_required
def book_session(request, counsellor_id):
    counsellor = get_object_or_404(CounsellorProfile, counsellor_id=counsellor_id)
    today = timezone.localdate()
    availability = counsellor.availability.filter(
        is_available=True, date__gte=today
    ).order_by('date', 'start_time')

    if request.method == 'POST':
        session_id = request.POST.get('session_id')
        with transaction.atomic():
            try:
                selected_availability = (
                    CounsellorAvailability.objects.select_for_update().get(
                        availability=session_id,
                        counsellor=counsellor,
                        is_available=True,
                        date__gte=today,
                    )
                )
            except (CounsellorAvailability.DoesNotExist, ValueError, TypeError):
                messages.error(request, "That session is no longer available.")
                return redirect('book_session', counsellor_id=counsellor_id)

            Booking.objects.create(
                user=request.user,
                availability=selected_availability,
                date=selected_availability.date,
                status='pending',
            )
            selected_availability.is_available = False
            selected_availability.save(update_fields=['is_available'])

        messages.success(request, "Booking successful!")
        return redirect('view_bookings')

    return render(request, 'book_session.html', {
        'counsellor': counsellor,
        'availability': availability,
    })

@login_required
def set_availability(request):
    if not is_counsellor(request.user):
        messages.error(request, "You do not have permission to access this page.")
        return redirect('home')

    counsellor_profile = getattr(request.user, 'counsellorprofile', None)
    if counsellor_profile is None:
        messages.error(request, 'Counsellor profile not found.')
        return redirect('home')

    if request.method == 'POST':
        form = counsellor_availability_form(request.POST)
        if form.is_valid():
            availability = form.save(commit=False)
            availability.counsellor = counsellor_profile

            if CounsellorAvailability.objects.filter(
                counsellor=availability.counsellor,
                date=availability.date,
                start_time=availability.start_time,
            ).exists():
                messages.error(request, "Availability for this time already exists.")
            else:
                availability.save()
                messages.success(request, "Availability successfully set!")
            return redirect('set_availability')
    else:
        form = counsellor_availability_form()

    return render(request, 'set_availability.html', {'form': form})

@login_required
def edit_availability(request, availability_id):
    if not is_counsellor(request.user):
        messages.error(request, "You do not have permission to access this page.")
        return redirect('home')

    counsellor_profile = getattr(request.user, 'counsellorprofile', None)
    if counsellor_profile is None:
        messages.error(request, 'Counsellor profile not found.')
        return redirect('home')

    availability = get_object_or_404(
        CounsellorAvailability,
        availability=availability_id,
        counsellor_id=counsellor_profile.counsellor_id,
    )

    if not availability.is_available:
        messages.error(
            request,
            'This slot is currently booked. Cancel or rebook the booking first.',
        )
        return redirect('counsellor_home')

    if request.method == 'POST':
        form = counsellor_availability_form(request.POST, instance=availability)
        if form.is_valid():
            duplicate = (
                CounsellorAvailability.objects.filter(
                    counsellor=counsellor_profile,
                    date=form.cleaned_data['date'],
                    start_time=form.cleaned_data['start_time'],
                )
                .exclude(availability=availability.availability)
                .exists()
            )
            if duplicate:
                form.add_error(None, 'You already have a slot at this date and time.')
            else:
                form.save()
                messages.success(request, 'Availability updated successfully.')
                return redirect('counsellor_home')
        else:
            messages.error(request, 'Please correct the errors below.')
    else:
        form = counsellor_availability_form(instance=availability)

    return render(request, 'edit_availability.html', {'form': form, 'availability': availability})

@login_required
def counsellor_rebook(request, booking_id):
    if not is_counsellor(request.user):
        return redirect('home')

    counsellor_profile = getattr(request.user, 'counsellorprofile', None)
    if counsellor_profile is None:
        messages.error(request, 'Counsellor profile not found.')
        return redirect('home')

    booking = get_object_or_404(
        Booking.objects.select_related('availability'),
        booking_id=booking_id,
        availability__counsellor=counsellor_profile,
    )
    today = timezone.localdate()
    available_slots = (
        CounsellorAvailability.objects.filter(
            counsellor=counsellor_profile, is_available=True, date__gte=today
        )
        .exclude(availability=booking.availability_id)
        .order_by('date', 'start_time')
    )

    if request.method == 'POST':
        new_availability_id = request.POST.get('new_availability')
        with transaction.atomic():
            booking = get_object_or_404(
                Booking.objects.select_for_update(),
                booking_id=booking_id,
                availability__counsellor=counsellor_profile,
            )
            try:
                new_slot = CounsellorAvailability.objects.select_for_update().get(
                    availability=new_availability_id,
                    counsellor=counsellor_profile,
                    is_available=True,
                    date__gte=today,
                )
            except (CounsellorAvailability.DoesNotExist, ValueError, TypeError):
                messages.error(request, "Please choose an available slot.")
                return redirect('counsellor_rebook', booking_id=booking_id)

            old_slot = booking.availability
            old_slot.is_available = True
            old_slot.save(update_fields=['is_available'])

            booking.availability = new_slot
            booking.date = new_slot.date
            booking.status = 'pending'
            booking.save()

            new_slot.is_available = False
            new_slot.save(update_fields=['is_available'])

        messages.success(request, "Booking successfully rebooked.")
        return HttpResponseRedirect(reverse('counsellor_home'))

    return render(request, 'counsellor_rebook.html', {
        'booking': booking,
        'available_slots': available_slots,
    })


@login_required
def counsellor_cancel_booking(request, booking_id):
    if not is_counsellor(request.user):
        return redirect('home')

    counsellor_profile = getattr(request.user, 'counsellorprofile', None)
    if counsellor_profile is None:
        messages.error(request, 'Counsellor profile not found.')
        return redirect('home')

    if request.method != 'POST':
        return HttpResponseRedirect(reverse('counsellor_home'))

    with transaction.atomic():
        booking = get_object_or_404(
            Booking.objects.select_for_update(),
            booking_id=booking_id,
            availability__counsellor=counsellor_profile,
        )
        if booking.status == 'pending':
            booking.status = 'canceled'
            booking.save(update_fields=['status'])

            availability = booking.availability
            availability.is_available = True
            availability.save(update_fields=['is_available'])

            messages.success(request, "Booking canceled successfully.")

    return HttpResponseRedirect(reverse('counsellor_home'))
