from django.urls import path

from ..views.api import pdf_nc

app_name = 'dte_pdf'
urlpatterns = [
    path('nc/', pdf_nc, name='pdf_nc'),
]
