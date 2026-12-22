from django.urls import path

from . import password_change, team_roles, team_verification, views

urlpatterns = [
    path('auth/login/', views.login),
    path('auth/password-change/', password_change.requests),
    path('auth/password-change/complete/', password_change.complete),
    path('auth/logout/', views.logout),
    path('auth/me/', views.me),
    path('auth/profile/', views.account_profile),
    path('auth/profile/image/', views.account_avatar),
    path('businesses/', views.businesses),
    path('businesses/switcher-summary/', views.business_switcher_summary),
    path('businesses/<int:business_id>/dashboard-activity/', views.dashboard_activity),
    path('businesses/<int:business_id>/profile/', views.business_profile),
    path('businesses/<int:business_id>/label-calibration/', views.label_calibration),
    path('businesses/<int:business_id>/logo/', views.business_logo),
    path('businesses/<int:business_id>/employees/', views.employees),
    path('businesses/<int:business_id>/employees/<int:user_id>/permissions/', views.employee_permissions),
    path('businesses/<int:business_id>/employees/<int:user_id>/status/', views.employee_status),
    path('businesses/<int:business_id>/employees/<int:user_id>/role/', team_roles.assign_role),
    path('businesses/<int:business_id>/employees/<int:user_id>/shop/', views.employee_shop),
    path('businesses/<int:business_id>/team/roles/', team_roles.roles),
    path('businesses/<int:business_id>/team/roles/<int:role_id>/', team_roles.roles),
    path('businesses/<int:business_id>/team/invitations/', team_verification.request_verification),
    path('businesses/<int:business_id>/employees/<int:user_id>/phone-change/', team_verification.request_verification),
    path('auth/team-verification/', team_verification.confirm_verification),
    path('businesses/<int:business_id>/inventory-settings/', views.inventory_settings),
]
