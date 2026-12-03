from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView, TokenVerifyView
from . import views

<<<<<<< Updated upstream
urlpatterns =[
    path('', views.lista_libros, name = 'lista_libros'),
    path('crear/', views.crear_libro, name= 'crear_libro'),
    path('editar/<int:id>/', views.editar_libro, name = 'editar_libro'),
    path('eliminar/<int:id>/', views.eliminar_libro, name = 'eliminar_libro'),
=======
urlpatterns = [
  
    path('', views.lista_libros, name='lista_libros'),
    path('crear/', views.crear_libro, name='crear_libro'),
    path('editar/<int:id>/', views.editar_libro, name='editar_libro'),
    path('eliminar/<int:id>/', views.eliminar_libro, name='eliminar_libro'),

    path('login/', views.login_view, name='login'),
    path('api/login/', views.LoginAPIView.as_view(), name='api_login'),
    path('logout/', views.logout_view, name='logout'),


    path('api/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('api/token/verify/', TokenVerifyView.as_view(), name='token_verify'),
    path('api/logout/', views.LogoutAPIView.as_view(), name='api_logout'),

   
>>>>>>> Stashed changes
    path('api/libros/', views.LibrosApiView.as_view(), name='api_libros'),
    path('api/libros/<int:id>/', views.LibroDetalleApiView.as_view(), name='api_libro_detalle'),
]
