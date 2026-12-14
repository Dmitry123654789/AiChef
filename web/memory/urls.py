"""Маршруты памяти."""
from django.urls import path

from memory import views

app_name = 'memory'

urlpatterns = [
    path('', views.index, name='index'),
    path('api/save/', views.save, name='save'),
    path('api/<int:item_id>/delete/', views.delete, name='delete'),
]
