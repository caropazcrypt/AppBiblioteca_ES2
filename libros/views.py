
from datetime import datetime, timezone as datetime_timezone
from functools import wraps
from django.contrib.auth import authenticate, login, logout
from django.views.decorators.http import require_POST
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.conf import settings
from django.db import transaction

from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.exceptions import InvalidToken
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework_simplejwt.tokens import RefreshToken, TokenError

from .models import Libro, SesionUsuario


def sesion_requerida(view_func):
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect("login")

        refresh_cookie = request.COOKIES.get("refresh_token")

        if not refresh_cookie:
            return redirect("login")

        try:
            token = RefreshToken(refresh_cookie)

            sesion = SesionUsuario.objects.filter(
                usuario=request.user,
                token_jti=str(token["jti"]),
                fecha_revocacion__isnull=True
            ).first()

            if not sesion or not sesion.activa:
                return redirect("login")

        except (TokenError, InvalidToken, KeyError, TypeError, ValueError):
            return redirect("login")

        return view_func(request, *args, **kwargs)

    return wrapper


def configurar_cookie_refresh(respuesta, refresh_token):
    token = RefreshToken(refresh_token)
    tiempo_restante = max(
        0,
        int(token["exp"]) - int(timezone.now().timestamp())
    )

    respuesta.set_cookie(
        key="refresh_token",
        value=refresh_token,
        max_age=tiempo_restante,
        httponly=True,
        secure=not settings.DEBUG,
        samesite="Lax",
        path="/"
    )

    return respuesta


@sesion_requerida
def lista_libros(request):
    libros = Libro.objects.all()
    return render(request, "libros/lista_libros.html", {"libros": libros})


@sesion_requerida
def crear_libro(request):
    if request.method == "POST":
        titulo = request.POST.get("titulo", "").strip()
        autor = request.POST.get("autor", "").strip()
        isbn = request.POST.get("isbn", "").strip()
        fecha_publicacion = request.POST.get("fecha_publicacion", "")
        disponible = "disponible" in request.POST

        if not titulo or not autor or not isbn or not fecha_publicacion:
            return render(request, "libros/crear_libro.html", {
                "error": "Todos los campos son obligatorios."
            })

        if len(titulo) > 200:
            return render(request, "libros/crear_libro.html", {
                "error": "El título no puede superar los 200 caracteres."
            })

        if len(autor) > 150 or not any(letra.isalpha() for letra in autor):
            return render(request, "libros/crear_libro.html", {
                "error": "El autor debe contener letras y no superar los 150 caracteres."
            })

        if not isbn.isdigit() or len(isbn) not in (10, 13):
            return render(request, "libros/crear_libro.html", {
                "error": "El ISBN debe contener 10 o 13 dígitos numéricos."
            })

        if Libro.objects.filter(isbn=isbn).exists():
            return render(request, "libros/crear_libro.html", {
                "error": "Ya existe un libro registrado con este ISBN."
            })

        try:
            fecha = datetime.strptime(fecha_publicacion, "%Y-%m-%d").date()
        except (ValueError, TypeError):
            return render(request, "libros/crear_libro.html", {
                "error": "La fecha de publicación no es válida."
            })

        if fecha > timezone.localdate():
            return render(request, "libros/crear_libro.html", {
                "error": "La fecha de publicación no puede ser futura."
            })

        Libro.objects.create(
            titulo=titulo,
            autor=autor,
            isbn=isbn,
            fecha_publicacion=fecha,
            disponible=disponible
        )

        return redirect("lista_libros")

    return render(request, "libros/crear_libro.html")


@sesion_requerida
def editar_libro(request, id):
    libro = get_object_or_404(Libro, id=id)

    return render(request, "libros/editar_libro.html", {
        "libro_id": libro.id
    })


@sesion_requerida
def eliminar_libro(request, id):
    libro = get_object_or_404(Libro, id=id)

    return render(request, "libros/eliminar_libro.html", {
        "libro_id": libro.id
    })


def login_view(request):
    return render(request, "libros/login.html")


class LoginAPIView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        username = request.data.get("username")
        password = request.data.get("password")

        if not isinstance(username, str) or not isinstance(password, str):
            return Response(
                {"error": "Usuario y contraseña son obligatorios."},
                status=status.HTTP_400_BAD_REQUEST
            )

        usuario = authenticate(
            request=request,
            username=username,
            password=password
        )

        if usuario is None:
            return Response(
                {"error": "Credenciales incorrectas."},
                status=status.HTTP_401_UNAUTHORIZED
            )

        login(request, usuario)

        refresh = RefreshToken.for_user(usuario)

        fecha_expiracion = datetime.fromtimestamp(
            int(refresh["exp"]),
            tz=datetime_timezone.utc
        )

        SesionUsuario.objects.create(
            usuario=usuario,
            token_jti=str(refresh["jti"]),
            fecha_expiracion=fecha_expiracion,
            agente_usuario=request.META.get("HTTP_USER_AGENT", ""),
            direccion_ip=request.META.get("REMOTE_ADDR")
        )

        respuesta = Response({
            "access": str(refresh.access_token),
            "usuario": usuario.username
        }, status=status.HTTP_200_OK)

        configurar_cookie_refresh(respuesta, str(refresh))

        return respuesta


class RenovarTokenAPIView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        refresh_cookie = request.COOKIES.get("refresh_token")

        if not refresh_cookie:
            return Response(
                {"error": "No existe una sesión activa."},
                status=status.HTTP_401_UNAUTHORIZED
            )

        try:
            with transaction.atomic():
                token_anterior = RefreshToken(refresh_cookie)
                usuario_id = token_anterior["user_id"]
                jti_anterior = str(token_anterior["jti"])

                sesion = SesionUsuario.objects.select_for_update().filter(
                    usuario_id=usuario_id,
                    token_jti=jti_anterior,
                    fecha_revocacion__isnull=True
                ).first()

                if not sesion or not sesion.activa:
                    raise AuthenticationFailed("La sesión no está activa.")

                serializer = TokenRefreshSerializer(
                    data={"refresh": refresh_cookie}
                )

                serializer.is_valid(raise_exception=True)
                datos = serializer.validated_data

                nuevo_refresh = datos.get("refresh")

                if nuevo_refresh:
                    token_nuevo = RefreshToken(nuevo_refresh)

                    sesion.token_jti = str(token_nuevo["jti"])
                    sesion.fecha_expiracion = datetime.fromtimestamp(
                        int(token_nuevo["exp"]),
                        tz=datetime_timezone.utc
                    )
                    sesion.save(update_fields=[
                        "token_jti",
                        "fecha_expiracion"
                    ])

            respuesta = Response({
                "access": datos["access"]
            }, status=status.HTTP_200_OK)

            if nuevo_refresh:
                configurar_cookie_refresh(respuesta, nuevo_refresh)

            return respuesta

        except (TokenError, InvalidToken, AuthenticationFailed, KeyError, TypeError, ValueError):
            respuesta = Response(
                {"error": "La sesión expiró o el token no es válido."},
                status=status.HTTP_401_UNAUTHORIZED
            )
            respuesta.delete_cookie("refresh_token", path="/")
            return respuesta


@require_POST
def logout_view(request):
    refresh_cookie = request.COOKIES.get("refresh_token")

    if refresh_cookie:
        try:
            token = RefreshToken(refresh_cookie)

            token.blacklist()

            SesionUsuario.objects.filter(
                usuario_id=token["user_id"],
                token_jti=str(token["jti"]),
                fecha_revocacion__isnull=True
            ).update(fecha_revocacion=timezone.now())

        except (TokenError, InvalidToken, KeyError, TypeError, ValueError):
            pass

    logout(request)

    respuesta = redirect("login")
    respuesta.delete_cookie("refresh_token", path="/")

    return respuesta


class LogoutAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        refresh_token = request.data.get("refresh")

        if not refresh_token:
            return Response(
                {"error": "El Refresh Token es obligatorio."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            token = RefreshToken(refresh_token)

            if str(token["user_id"]) != str(request.user.pk):
                return Response(
                    {"error": "El token no pertenece al usuario autenticado."},
                    status=status.HTTP_403_FORBIDDEN
                )

            token.blacklist()

            SesionUsuario.objects.filter(
                token_jti=str(token["jti"]),
                usuario=request.user,
                fecha_revocacion__isnull=True
            ).update(fecha_revocacion=timezone.now())

            respuesta = Response(
                {"mensaje": "Sesión cerrada correctamente."},
                status=status.HTTP_200_OK
            )
            respuesta.delete_cookie("refresh_token", path="/")

            return respuesta

        except (TokenError, InvalidToken, KeyError, TypeError, ValueError):
            return Response(
                {"error": "El Refresh Token es inválido o ya fue revocado."},
                status=status.HTTP_400_BAD_REQUEST
            )


class LibrosApiView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        libros = Libro.objects.all()

        datos = [{
            "id": libro.id,
            "titulo": libro.titulo,
            "autor": libro.autor,
            "isbn": libro.isbn,
            "fecha_publicacion": str(libro.fecha_publicacion),
            "disponible": libro.disponible
        } for libro in libros]

        return Response(datos, status=status.HTTP_200_OK)

    def post(self, request):
        titulo = request.data.get("titulo")
        autor = request.data.get("autor")
        isbn = request.data.get("isbn")
        fecha_publicacion = request.data.get("fecha_publicacion")
        disponible = request.data.get("disponible")

        if not titulo or not autor or not isbn or not fecha_publicacion or disponible is None:
            return Response(
                {"error": "Todos los campos son obligatorios."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if not isinstance(titulo, str) or not isinstance(autor, str):
            return Response(
                {"error": "El título y el autor deben ser texto."},
                status=status.HTTP_400_BAD_REQUEST
            )

        titulo = titulo.strip()
        autor = autor.strip()
        isbn = str(isbn).strip()

        if not titulo or len(titulo) > 200:
            return Response(
                {"error": "El título es obligatorio y no puede superar los 200 caracteres."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if not autor or len(autor) > 150 or not any(letra.isalpha() for letra in autor):
            return Response(
                {"error": "El autor debe contener letras y no superar los 150 caracteres."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if not isbn.isdigit() or len(isbn) not in (10, 13):
            return Response(
                {"error": "El ISBN debe contener 10 o 13 dígitos numéricos."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if Libro.objects.filter(isbn=isbn).exists():
            return Response(
                {"error": "Ya existe un libro con ese ISBN."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            fecha = datetime.strptime(fecha_publicacion, "%Y-%m-%d").date()
        except (ValueError, TypeError):
            return Response(
                {"error": "La fecha debe tener el formato AAAA-MM-DD y ser válida."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if fecha > timezone.localdate():
            return Response(
                {"error": "La fecha de publicación no puede ser futura."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if not isinstance(disponible, bool):
            return Response(
                {"error": "El campo disponible debe ser true o false."},
                status=status.HTTP_400_BAD_REQUEST
            )

        libro = Libro.objects.create(
            titulo=titulo,
            autor=autor,
            isbn=isbn,
            fecha_publicacion=fecha,
            disponible=disponible
        )

        return Response({
            "id": libro.id,
            "titulo": libro.titulo,
            "autor": libro.autor,
            "isbn": libro.isbn,
            "fecha_publicacion": str(libro.fecha_publicacion),
            "disponible": libro.disponible
        }, status=status.HTTP_201_CREATED)


class LibroDetalleApiView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, id):
        libro = get_object_or_404(Libro, id=id)

        datos = {
            "id": libro.id,
            "titulo": libro.titulo,
            "autor": libro.autor,
            "isbn": libro.isbn,
            "fecha_publicacion": str(libro.fecha_publicacion),
            "disponible": libro.disponible
        }

        return Response(datos, status=status.HTTP_200_OK)

    def put(self, request, id):
        libro = get_object_or_404(Libro, id=id)

        titulo = request.data.get("titulo")
        autor = request.data.get("autor")
        isbn = request.data.get("isbn")
        fecha_publicacion = request.data.get("fecha_publicacion")
        disponible = request.data.get("disponible")

        if not titulo or not autor or not isbn or not fecha_publicacion or disponible is None:
            return Response(
                {"error": "Todos los campos son obligatorios."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if not isinstance(titulo, str) or not isinstance(autor, str):
            return Response(
                {"error": "El título y el autor deben ser texto."},
                status=status.HTTP_400_BAD_REQUEST
            )

        titulo = titulo.strip()
        autor = autor.strip()
        isbn = str(isbn).strip()

        if not titulo or len(titulo) > 200:
            return Response(
                {"error": "El título es obligatorio y no puede superar los 200 caracteres."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if not autor or len(autor) > 150 or not any(letra.isalpha() for letra in autor):
            return Response(
                {"error": "El autor debe contener letras y no superar los 150 caracteres."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if not isbn.isdigit() or len(isbn) not in (10, 13):
            return Response(
                {"error": "El ISBN debe contener 10 o 13 dígitos numéricos."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if Libro.objects.filter(isbn=isbn).exclude(id=libro.id).exists():
            return Response(
                {"error": "Ya existe otro libro con ese ISBN."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            fecha = datetime.strptime(fecha_publicacion, "%Y-%m-%d").date()
        except (ValueError, TypeError):
            return Response(
                {"error": "La fecha debe tener el formato AAAA-MM-DD y ser válida."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if fecha > timezone.localdate():
            return Response(
                {"error": "La fecha de publicación no puede ser futura."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if not isinstance(disponible, bool):
            return Response(
                {"error": "El campo disponible debe ser true o false."},
                status=status.HTTP_400_BAD_REQUEST
            )

        libro.titulo = titulo
        libro.autor = autor
        libro.isbn = isbn
        libro.fecha_publicacion = fecha
        libro.disponible = disponible
        libro.save()

        return Response({
            "id": libro.id,
            "titulo": libro.titulo,
            "autor": libro.autor,
            "isbn": libro.isbn,
            "fecha_publicacion": str(libro.fecha_publicacion),
            "disponible": libro.disponible
        }, status=status.HTTP_200_OK)

    def delete(self, request, id):
        libro = get_object_or_404(Libro, id=id)
        libro.delete()

        return Response(status=status.HTTP_204_NO_CONTENT)
