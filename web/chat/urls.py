"""Маршруты чата."""
from django.urls import path

from chat import views

app_name = 'chat'

urlpatterns = [
    path('', views.index, name='index'),
    path('chat/new/', views.new_chat, name='new'),
    path('chat/<int:chat_id>/', views.chat_page, name='page'),
    path('chat/<int:chat_id>/delete/', views.delete_chat, name='delete'),
    path('api/chat/<int:chat_id>/message/', views.api_message, name='message'),
    path('api/chat/<int:chat_id>/move/', views.api_move, name='move'),
    path('api/chat/<int:chat_id>/delete-items/', views.api_delete_items, name='delete_items'),
    path('api/chat/<int:chat_id>/edit-items/', views.api_edit_items, name='edit_items'),
    path('api/chat/<int:chat_id>/cart-link/', views.api_cart_link, name='cart_link'),
    path('api/chat/<int:chat_id>/cart-remove/', views.api_cart_remove, name='cart_remove'),
    path('api/chat/<int:chat_id>/cart-restore/', views.api_cart_restore, name='cart_restore'),
    path('api/progress/<str:request_id>/', views.api_progress, name='progress'),
    path('api/progress/<str:request_id>/cancel/', views.api_cancel, name='cancel'),
    path('api/pending/<int:pending_id>/confirm/', views.api_confirm, name='confirm'),
    path('api/pending/<int:pending_id>/reject/', views.api_reject, name='reject'),
]
