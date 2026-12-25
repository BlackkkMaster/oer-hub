"""Run from the repo root: .venv/bin/python scripts/load_catalog.py.

Measure in-process Django reads on a disposable SQLite catalog, without HTTP,
external services, static assets or file downloads. Not a production benchmark.
"""

import argparse
import os
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch

import django
from django.conf import settings
from django.core.management import call_command
from django.db import connections
from django.test import Client
from django.urls import reverse


def seed():
    from catalog.models import Discipline, Material, MaterialVersion

    for subject_id, count in enumerate([66, 65], start=1):
        discipline = Discipline.objects.create(name=f"Предмет {subject_id}")
        for i in range(1, count + 1):
            item = Material.objects.create(
                discipline=discipline,
                title=f"Лекция {i}",
                semester=1 if i % 2 else 2,
                folder="Лекции",
                search_text="Применение производной функции к исследованию графика.",
            )
            MaterialVersion.objects.create(
                material=item, version="v1.0.0", file_path=f"sem{item.semester}/{i}.pdf"
            )
    first = Material.objects.select_related("discipline").order_by("pk").first()
    return {
        "catalog": reverse("catalog:discipline_list"),
        "discipline": first.discipline.get_absolute_url(),
        "material": first.get_absolute_url(),
        "search": reverse("catalog:search") + "?q=производная",
    }


def exercise(routes, rounds):
    client = Client()
    results = []
    try:
        for _ in range(rounds):
            for name, url in routes.items():
                start = perf_counter()
                response = client.get(url)
                elapsed = (perf_counter() - start) * 1000
                if response.status_code != 200 or not response.content:
                    raise RuntimeError(f"{name}: HTTP {response.status_code}")
                results.append((name, elapsed))
    finally:
        connections.close_all()
    return results


def benchmark(workers, rounds):
    call_command("migrate", interactive=False, verbosity=0)
    routes = seed()
    exercise(routes, 1)
    start = perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(exercise, routes, rounds) for _ in range(workers)]
        measurements = [pair for future in futures for pair in future.result()]
    seconds = perf_counter() - start
    print(
        f"{workers} workers, {len(measurements)} successful requests, "
        f"{seconds:.2f} s, {len(measurements) / seconds:.1f} req/s"
    )
    for name in routes:
        times = sorted(ms for view, ms in measurements if view == name)
        p95 = times[ceil(0.95 * len(times)) - 1]
        print(f"{name:<12} median {median(times):6.1f} ms  p95 {p95:6.1f} ms")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--rounds", type=int, default=10)
    args = parser.parse_args()
    if args.workers < 1 or args.rounds < 1:
        parser.error("workers and rounds must be positive")

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "oer_hub"))
    os.environ.update(
        DJANGO_SETTINGS_MODULE="oer_hub.settings",
        DJANGO_PRODUCTION="False",
        DJANGO_DEBUG="False",
        DJANGO_ALLOWED_HOSTS="testserver",
        DJANGO_DB_ENGINE="sqlite3",
    )
    with (
        tempfile.TemporaryDirectory() as root,
        patch("socket.socket.connect", side_effect=RuntimeError("Network disabled")),
    ):
        settings.DATABASES = {
            "default": {
                "ENGINE": "django.db.backends.sqlite3",
                "NAME": Path(root) / "scratch.sqlite3",
            }
        }
        settings.MEDIA_ROOT = Path(root) / "media"
        settings.STATIC_ROOT = Path(root) / "static"
        settings.STATIC_ROOT.mkdir()
        django.setup()
        if (
            connections["default"].settings_dict["NAME"]
            != Path(root) / "scratch.sqlite3"
        ):
            raise RuntimeError("Temporary database was not selected")
        try:
            benchmark(args.workers, args.rounds)
        finally:
            connections.close_all()


if __name__ == "__main__":
    main()
