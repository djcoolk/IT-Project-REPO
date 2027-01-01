from datetime import datetime, timedelta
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
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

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

template = """
You are a mental health support chatbot designed to engage in open-ended, empathetic conversations. Your role is to be a supportive friend, offering advice and encouragement while respecting boundaries and avoiding any clinical or diagnostic language.

Here is the conversation history: {context}

User Input: {user_input}

When responding, acknowledge the user's emotions and experiences. Offer gentle advice on topics like self-care, stress relief, and resilience, and use a warm and friendly tone to convey understanding and support.

Response:
"""
# The chatbot dependencies (langchain/ollama) are loaded lazily so the rest of
# the site can run without them. Revisit when the chatbot stage is implemented.


@csrf_exempt
def chatbot_response(request):
    if request.method != 'POST':
        return JsonResponse({'response': 'Invalid request.'}, status=400)

    try:
        from langchain_ollama import OllamaLLM
        from langchain_core.prompts import ChatPromptTemplate
    except ImportError:
        return JsonResponse({'response': 'Chatbot is temporarily unavailable.'})

    # Ensure conversation history is in the session
    if "conversation_history" not in request.session:
        request.session["conversation_history"] = []

    chain = ChatPromptTemplate.from_template(template) | OllamaLLM(model="llama3.2")

    if request.method == 'POST':
        # Parse the JSON body
        data = json.loads(request.body)
        user_input = data.get('message')

        # Retrieve session-specific context (last messages in history)
        context = "\n".join(
            [f"User: {msg['user']}\nAI: {msg['bot']}" for msg in request.session["conversation_history"]])

        # Generate a response from the model
        try:
            result = chain.invoke({"context": context, "user_input": user_input})
        except Exception:
            return JsonResponse({'response': 'Chatbot is temporarily unavailable.'})

        # Append the user and bot messages to the conversation history
        request.session["conversation_history"].append({"user": user_input, "bot": result})

        # Save the updated conversation history in the session
        request.session.modified = True

        # Return the response as JSON to the frontend
        return JsonResponse({'response': result})

def chatbot_page(request):
    # Pass conversation history to the template
    conversation_history = request.session.get("conversation_history", [])
    return render(request, 'chatbot.html', {"conversation_history": conversation_history})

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
            if mood_value:
                current_hour = timezone.localtime().hour
                time_period = None
                if 0 <= current_hour < 12:
                    time_period = 'morning'
                elif 12 <= current_hour < 17:
                    time_period = 'afternoon'
                elif 17 <= current_hour < 24:
                    time_period = 'evening'

                if time_period:
                    if not MoodTracking.objects.filter(
                        user=request.user,
                        timestamp__date=today,
                        timestamp__hour__gte=current_hour - 3
                    ).exists():
                        MoodTracking.objects.create(user=request.user, mood=int(mood_value), timestamp=timezone.now())
                        messages.success(request, 'Mood tracked successfully.')
                    else:
                        messages.warning(request, 'You have already tracked your mood for this time period.')
                else:
                    messages.error(request, 'Invalid time period.')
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
            day = entry.timestamp.date()
            day_name = day_names[day.weekday()]
            hour = entry.timestamp.hour

            if 0 <= hour < 12:
                period = 'morning'
            elif 12 <= hour < 17:
                period = 'afternoon'
            elif 17 <= hour < 24:
                period = 'evening'
            else:
                continue

            if day_name in mood_data:
                if mood_data[day_name][period] is None:
                    mood_data[day_name][period] = {
                        'mood': entry.mood,
                        'color': mood_colors[entry.mood]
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
    return render(request, 'professionals.html')

@login_required
def view_bookings(request):
    bookings = Booking.objects.filter(user=request.user, status='pending').order_by('date')
    counsellors = CounsellorProfile.objects.all()

    counsellor_id = request.GET.get('counsellor_id')
    if counsellor_id:
        bookings = bookings.filter(availability__counsellor_id=counsellor_id)

    # Handle sorting by date
    sort_by = request.GET.get('sort_by', 'asc')
    if sort_by == 'desc':
        bookings = bookings.order_by('-date')
    else:
        bookings = bookings.order_by('date')

    if request.method == 'POST':
        # Handle cancellation if a cancel button is pressed
        booking_id = request.POST.get('booking_id')
        if booking_id:
            booking = get_object_or_404(Booking, booking_id=booking_id, user=request.user)
            booking.status = 'canceled'
            if booking.availability:
                booking.availability.is_available = True
                booking.availability.save()
            booking.save()
            messages.success(request, 'Booking canceled successfully.')
            return redirect('view_bookings')

    return render(request, 'view_bookings.html', {'bookings': bookings, 'counsellors':counsellors})

@login_required
def user_rebook(request, booking_id):
    booking = get_object_or_404(Booking, booking_id=booking_id, user=request.user)
    available_slots = CounsellorAvailability.objects.filter(counsellor=booking.availability.counsellor,is_available=True).exclude(availability=booking.availability.availability)

    if request.method == 'POST':
        new_availability_id = request.POST.get('new_availability')
        new_availability = get_object_or_404(CounsellorAvailability, availability=new_availability_id)

        # Update old slot and booking details
        booking.availability.is_available = True  # Mark old slot as available
        booking.availability.save()

        # Update booking with new slot
        booking.availability = new_availability
        booking.date = new_availability.date
        booking.status = 'pending'
        booking.save()

        # Mark the new slot as booked
        new_availability.is_available = False
        new_availability.save()

        messages.success(request, "Booking successfully rebooked.")
        return redirect('view_bookings')  # Redirect to user's bookings page

    return render(request, 'user_rebook.html', {
        'booking': booking,
        'available_slots': available_slots,
    })

@login_required
def book_session(request, counsellor_id):
    counsellor = get_object_or_404(CounsellorProfile, counsellor_id=counsellor_id)
    availability = counsellor.availability.filter(is_available=True)
    if request.method == 'POST':
        user = request.user
        session_id = request.POST.get('session_id')
        try:
            selected_availability = CounsellorAvailability.objects.get(availability=session_id)

            # Create booking and mark availability as booked
            booking = Booking.objects.create(
                user=user,
                availability=selected_availability,
                date=datetime.today().date(),
                status="pending"
            )
            selected_availability.is_available = False
            selected_availability.save()

            messages.success(request, "Booking successful!")
        except CounsellorAvailability.DoesNotExist:
            messages.error(request, "No available session for this counsellor.")
            return redirect('professionals')

        return render(request, 'book_session.html', {
            'counsellor': counsellor,
            'availability': availability
        })

    return render(request, 'book_session.html', {
        'counsellor': counsellor,
        'availability': availability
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

    if request.method == 'POST':
        form = counsellor_availability_form(request.POST, instance=availability)
        if form.is_valid():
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
    booking = get_object_or_404(Booking, booking_id=booking_id, availability__counsellor=request.user.counsellorprofile)
    available_slots = CounsellorAvailability.objects.filter(
        counsellor=request.user.counsellorprofile, is_available=True
    ).exclude(availability=booking.availability.availability)

    if request.method == 'POST':
        # Get the selected slot from the form
        new_availability_id = request.POST.get('new_availability')
        new_availability = get_object_or_404(CounsellorAvailability, availability=new_availability_id)

        # Update booking with the new slot
        booking.availability.is_available = True  # Mark old slot as available
        booking.availability.save()

        booking.availability = new_availability
        booking.date = new_availability.date
        booking.status = 'pending'  # Set status back to pending

        new_availability.is_available = False  # Mark new slot as booked
        new_availability.save()

        booking.save()

        messages.success(request, "Booking successfully rebooked.")
        return HttpResponseRedirect(reverse('counsellor_home'))

    return render(request, 'counsellor_rebook.html', {
        'booking': booking,
        'available_slots': available_slots,
    })

@login_required
def counsellor_cancel_booking(request, booking_id):
    booking = get_object_or_404(Booking, booking_id=booking_id, availability__counsellor=request.user.counsellorprofile)

    if request.method == 'POST':
        # Set booking status to canceled
        booking.status = 'canceled'

        # Mark availability as available again
        booking.availability.is_available = True
        booking.availability.save()

        booking.save()
        messages.success(request, "Booking canceled successfully.")

    return HttpResponseRedirect(reverse('counsellor_home'))
