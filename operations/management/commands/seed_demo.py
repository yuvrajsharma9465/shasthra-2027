"""Seed a single isolated, repeatable, synthetic local event."""

import random
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from operations.models import (
    Assignment,
    Attendance,
    Audit,
    Checkpoint,
    Evaluation,
    Event,
    Membership,
    MentorNote,
    Participant,
    Team,
)


class Command(BaseCommand):
    help = "Create sample data once, leaving previous demo activity in place."

    @transaction.atomic
    def handle(self, *args, **kwargs):
        if not settings.DEBUG or not settings.DEMO:
            raise CommandError("Use SHASTHRA_DEMO=1 with local development settings.")
        if Event.objects.filter(slug=settings.EVENT_SLUG, is_demo=True).exists():
            self.stdout.write("Demo already initialized. Existing changes preserved.")
            return
        if Event.objects.exists() or User.objects.exists():
            raise CommandError("Use an empty demo database.")
        rng = random.Random(2027)
        now = timezone.now()
        event = Event.objects.create(name="Shasthra 2027", slug=settings.EVENT_SLUG, is_demo=True)
        gate = Checkpoint.objects.create(
            event=event, opens=now - timedelta(days=1), closes=now + timedelta(days=365)
        )
        staff = {}
        for role, name in [
            ("admin", "Aarav Mehta"),
            ("coordinator", "Tara Rao"),
            ("mentor", "Isha Kapoor"),
            ("judge", "Arjun Singh"),
        ]:
            first, last = name.split()
            user = User.objects.create_user(
                "demo_" + role, first_name=first, last_name=last, password=None
            )
            staff[role] = Membership.objects.create(event=event, user=user, role=role)
        prefixes = "Pixel Quantum Byte Logic Nova Code Vector Signal Orbit Cobalt Flux Arc Astro Pulse Echo".split()
        suffixes = "Forge Labs Loom Works Stack Wave Grid Shift Spark Studio Circuit Crew Collective Link Engine Nexus Relay Core Sprint Foundry".split()
        tracks = ["Health tech", "Education", "Open innovation", "Sustainability", "Fintech"]
        projects = ["CareMap", "StudyNest", "RouteWise", "EcoMeter", "LedgerLane"]
        all_teams = []
        for idx in range(300):
            track = idx % len(tracks)
            name = f"{prefixes[idx % 15]} {suffixes[idx // 15]}"
            all_teams.append(
                Team(
                    name=name,
                    track=tracks[track],
                    event=event,
                    project=f"{projects[track]} {idx // 5 + 1:02}" if idx < 264 else "",
                )
            )
        Team.objects.bulk_create(all_teams)
        first = (
            "Asha Vihaan Kabir Maya Aditya Mira Aditi Arnav Riya Vivek Kavya Rohan Ayaan Karan "
            "Diya Ishan Priya Anika Neil Navya Anaya Aarush Rahul Sakshi Yash Sanvi Rehan Pooja "
            "Dev Nitika Soham Neha Mohit Ishita Avni Arjun Varun Tanvi Parth Naina"
        ).split()
        last = (
            "Shah Sharma Saini Patel Gill Gupta Khanna Bansal Verma Singh Kumar Das Rao Kapoor Mehta "
            "Malik Anand Arora Yadav Menon Bose Reddy Jain Desai Mishra Agarwal Roy Sen Nair Chopra "
            "Kaur Batra Sood Oberoi Dutta Joshi Bhat Chawla"
        ).split()
        names = [f"{a} {b}" for a in first for b in last]
        rng.shuffle(names)
        people = Participant.objects.bulk_create(
            [
                Participant(
                    name=names[i],
                    event=event,
                    registration=f"SH-{i + 1:04}",
                    team=all_teams[i // 5],
                )
                for i in range(1500)
            ],
            batch_size=150,
        )
        rng.shuffle(people)
        visits = []
        start = timezone.localtime().replace(minute=0, second=0, microsecond=0) - timedelta(hours=7)
        for i, count in enumerate([45, 129, 96, 194, 157, 278, 191, 86]):
            hour = start + timedelta(hours=i)
            max_seconds = max(0, min(3599, int((now - hour).total_seconds())))
            for _ in range(count):
                # Let a fresh demo exercise both recent check-in filters.
                manual = len(visits) % 11 != 0
                visits.append(
                    Attendance(
                        participant=people[len(visits)],
                        checkpoint=gate,
                        operator=staff["coordinator"],
                        arrived_at=hour + timedelta(seconds=rng.randint(0, max_seconds)),
                        method="manual" if manual else "qr",
                        reason="In-person roll call" if manual else "",
                    )
                )
        Attendance.objects.bulk_create(visits, batch_size=100)
        for i, team in enumerate(all_teams[:16]):
            j = Assignment.objects.create(team=team, staff=staff["judge"])
            m = Assignment.objects.create(team=team, staff=staff["mentor"])
            if i in (0, 2, 5, 7, 9, 11, 13, 14):
                Evaluation.objects.create(
                    assignment=j,
                    innovation=rng.randint(6, 10),
                    execution=rng.randint(6, 10),
                    impact=rng.randint(6, 10),
                    submitted_at=now if i not in (2, 5) else None,
                )
            if i % 3 == 0:
                MentorNote.objects.create(
                    assignment=m,
                    body="Walked through the prototype. Next step: test the main user flow with three volunteers.",
                )
        Audit.objects.create(
            actor=staff["admin"],
            action="Initialized demo",
            subject="1,500 participants · 300 teams",
        )
        self.stdout.write(
            self.style.SUCCESS("Demo ready: 1,500 participants, 300 teams, four roles.")
        )
