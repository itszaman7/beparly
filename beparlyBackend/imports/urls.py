from django.urls import path
from . import views

root = 'businesses/<int:business_id>/imports/'
urlpatterns = [
    path(root, views.ImportSessions.as_view()),
    path(root + 'types/', views.ImportTypes.as_view()),
    path(root + 'templates/<str:kind>/', views.ImportTemplate.as_view()),
    path(root + '<uuid:session_id>/', views.ImportDetail.as_view()),
    path(root + '<uuid:session_id>/process/', views.ImportProcess.as_view()),
    path(root + '<uuid:session_id>/resolve/', views.ImportResolve.as_view()),
    path(root + '<uuid:session_id>/errors/', views.ImportErrors.as_view()),
]
