from django.contrib import messages
from django.contrib.auth import login
from django.shortcuts import redirect, render

from .forms import RegistrationForm


def register(request):
    if request.method == 'POST':
        form = RegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, 'Your Drishti account is ready.')
            return redirect('panel:home')
    else:
        form = RegistrationForm()

    return render(request, 'accounts/register.html', {'form': form})
