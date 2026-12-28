from django.contrib.auth.views import LoginView
from django.urls import path

from . import views

urlpatterns = [
    path("login/", LoginView.as_view(template_name="login.html", redirect_authenticated_user=True)),
    path("auth", views.auth),
    path("auth/video", views.auth_video),
    path("api/camaras", views.camaras),
    path("api/camaras/<str:id>", views.camara_detalle),
    path("api/mover/<str:id>/<str:hacia>/<str:accion>", views.mover),
    path("api/centrar/<str:id>", views.centrar),
    path("api/sirena/<str:id>/<str:accion>", views.sirena),
    path("api/ajustes/<str:id>", views.ajustes),
    path("api/ajustes/<str:id>/<str:que>/<int:valor>", views.ajustar),
    path("api/horario/<str:id>", views.horario),
    path("api/posiciones/<str:id>", views.nueva_posicion),
    path("api/posiciones/<str:id>/<int:n>", views.posicion),
    path("api/movimiento/<str:id>", views.movimiento),
    path("api/personas", views.personas),
    path("api/foto/<str:clave>", views.foto),
    path("api/hablar/<str:id>", views.hablar),
    path("api/mensajes", views.mensajes),
    path("interno/stream/<str:id>.ts", views.stream_nube),
]
