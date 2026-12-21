from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('dte_pdf', '0002_tokenconsultapdf')]

    operations = [
        migrations.AlterField(
            model_name='tokenconsultapdf',
            name='expira_en',
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
