import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils.timezone import now
from users.models import Role

from catalog.models import (
    Course,
    Discipline,
    Material,
    MaterialVersion,
    Release,
    Semester,
)

User = get_user_model()


class Command(BaseCommand):
    help = "Seed database with 2 pilot department courses"

    def handle(self, *args, **options):
        org = os.getenv("GITEA_ORG_NAME", "department-oer")
        ext_url = os.getenv("GITEA_EXTERNAL_URL", "http://localhost:3000").rstrip("/")

        teacher, created = User.objects.get_or_create(
            username="teacher_demo",
            defaults={
                "email": "teacher@oer.local",
                "first_name": "Иван",
                "last_name": "Преподавателев",
            },
        )
        if created:
            teacher.set_password("TeacherDemo2026!")
            teacher.save()
        teacher.profile.role = Role.TEACHER
        teacher.profile.department = "Кафедра ПО"
        teacher.profile.git_username = "teacher_demo"
        teacher.profile.save()

        student, created = User.objects.get_or_create(
            username="student_demo",
            defaults={
                "email": "student@oer.local",
                "first_name": "Анна",
                "last_name": "Студентова",
            },
        )
        if created:
            student.set_password("StudentDemo2026!")
            student.save()
        student.profile.role = Role.STUDENT
        student.profile.department = "ЭФБО-02-26"
        student.profile.save()

        sem1, _ = Semester.objects.get_or_create(
            number=1, defaults={"name": "1 семестр", "is_active": True}
        )
        sem2, _ = Semester.objects.get_or_create(
            number=2, defaults={"name": "2 семестр", "is_active": True}
        )

        disc_prog, _ = Discipline.objects.get_or_create(
            name="Программирование",
            defaults={
                "code": "CS-101",
                "description": "Основы алгоритмизации и разработки на Python.",
            },
        )
        disc_db, _ = Discipline.objects.get_or_create(
            name="Базы данных",
            defaults={
                "code": "DB-201",
                "description": "Проектирование реляционных БД и SQL.",
            },
        )

        pilot_courses = [
            {
                "slug": "python-basics",
                "name": "Основы программирования на Python",
                "discipline": disc_prog,
                "semester": sem1,
                "description": (
                    "Вводный курс по Python 3.12: синтаксис, структуры "
                    "данных, функции, ООП и тестирование."
                ),
                "release_tag": "v1.0.0",
                "release_title": "Осенний выпуск 2026",
                "release_notes": "Конспекты лекций 1-6 и лабораторные работы.",
                "materials": [
                    (
                        "Лекция 1. Введение в Python",
                        "Типы данных, переменные и ввод-вывод.",
                        "lectures/lecture_01_intro.pdf",
                        245760,
                    ),
                    (
                        "Лабораторная работа 1",
                        "Задания по циклам и коллекциям.",
                        "labs/lab_01_collections.docx",
                        102400,
                    ),
                ],
            },
            {
                "slug": "databases-sql",
                "name": "Реляционные базы данных и SQL",
                "discipline": disc_db,
                "semester": sem2,
                "description": (
                    "Практический курс по проектированию схем, нормализации, "
                    "индексам и оптимизации запросов в PostgreSQL."
                ),
                "release_tag": "v1.0.0",
                "release_title": "Весенний выпуск 2026",
                "release_notes": "Учебные схемы, презентации и набор SQL-задач.",
                "materials": [
                    (
                        "Лекция 1. Нормализация данных",
                        "Первая, вторая и третья нормальные формы.",
                        "lectures/lecture_01_normalization.pdf",
                        318464,
                    ),
                    (
                        "Практикум по SELECT и JOIN",
                        "Примеры сложных запросов и агрегаций.",
                        "labs/sql_joins_pack.zip",
                        524288,
                    ),
                ],
            },
        ]

        for item in pilot_courses:
            repo_url = f"{ext_url}/{org}/{item['slug']}"
            course, _ = Course.objects.get_or_create(
                slug=item["slug"],
                defaults={
                    "name": item["name"],
                    "discipline": item["discipline"],
                    "semester": item["semester"],
                    "teacher": teacher,
                    "description": item["description"],
                    "is_published": True,
                    "git_repository_url": repo_url,
                    "git_clone_url": f"{repo_url}.git",
                },
            )
            release, _ = Release.objects.get_or_create(
                course=course,
                tag_name=item["release_tag"],
                defaults={
                    "title": item["release_title"],
                    "notes": item["release_notes"],
                    "archive_url": f"{repo_url}/archive/{item['release_tag']}.zip",
                    "published_at": now(),
                },
            )
            for title, desc, file_path, file_size in item["materials"]:
                material, _ = Material.objects.get_or_create(
                    course=course,
                    file_path=file_path,
                    defaults={
                        "title": title,
                        "description": desc,
                        "release": release,
                        "release_version": item["release_tag"],
                        "file_size": file_size,
                    },
                )
                MaterialVersion.objects.get_or_create(
                    material=material,
                    version=item["release_tag"],
                    defaults={
                        "file_path": file_path,
                        "file_size": file_size,
                        "changelog": desc,
                    },
                )

        self.stdout.write(
            self.style.SUCCESS("Pilot courses seeded successfully (2 courses).")
        )
