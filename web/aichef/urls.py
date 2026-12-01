from django.templatetags.static import static
from django.urls import include, path
from django.views.generic import RedirectView

urlpatterns = [
    # браузеры сами запрашивают /favicon.ico: отдаём им ту же иконку
    path('favicon.ico', RedirectView.as_view(url=static('img/logo.svg'), permanent=False)),
    path('memory/', include('memory.urls')),
    path('', include('chat.urls')),
]
