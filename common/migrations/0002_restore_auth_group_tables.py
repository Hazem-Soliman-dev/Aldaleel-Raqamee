from django.db import migrations


def restore_auth_group_tables(apps, schema_editor):
    existing_tables = set(schema_editor.connection.introspection.table_names())
    Group = apps.get_model('auth', 'Group')
    User = apps.get_model('auth', 'User')

    if Group._meta.db_table not in existing_tables:
        schema_editor.create_model(Group)
    else:
        m2m_group_perms = Group._meta.get_field('permissions').remote_field.through
        if m2m_group_perms._meta.db_table not in existing_tables:
            schema_editor.create_model(m2m_group_perms)

    m2m_user_groups = User._meta.get_field('groups').remote_field.through
    if m2m_user_groups._meta.db_table not in existing_tables:
        schema_editor.create_model(m2m_user_groups)


class Migration(migrations.Migration):
    """
    Restores auth_group, auth_group_permissions, and auth_user_groups tables
    dropped in 0001_drop_auth_group_tables so Django's ModelBackend and
    TransactionTestCase flush work cleanly across SQLite and PostgreSQL.
    """

    dependencies = [
        ('common', '0001_drop_auth_group_tables'),
    ]

    operations = [
        migrations.RunPython(restore_auth_group_tables, migrations.RunPython.noop),
    ]
