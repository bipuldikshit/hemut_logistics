"""Seed script — populates database with realistic logistics data."""

import asyncio
import logging
from datetime import datetime, timezone, timedelta

from sqlalchemy import select
from app.db.session import AsyncSessionLocal
from app.db.models import User, Channel, Membership, Message, Shipment
from app.core.security import hash_password

logger = logging.getLogger(__name__)


async def seed_database():
    """Seed the database with realistic logistics data."""
    async with AsyncSessionLocal() as db:
        # Check if data already exists
        existing = await db.execute(select(User).limit(1))
        if existing.scalar_one_or_none():
            logger.info("Database already seeded, skipping.")
            return

        logger.info("Seeding database with logistics data...")

        # ── Users ────────────────────────────────────────────────────
        users = {
            "dispatcher_jane": User(
                username="dispatcher_jane",
                email="jane@hemut.com",
                password_hash=hash_password("password123"),
                display_name="Jane Chen",
            ),
            "driver_mike": User(
                username="driver_mike",
                email="mike@hemut.com",
                password_hash=hash_password("password123"),
                display_name="Mike Rodriguez",
            ),
            "warehouse_raj": User(
                username="warehouse_raj",
                email="raj@hemut.com",
                password_hash=hash_password("password123"),
                display_name="Raj Patel",
            ),
            "manager_sarah": User(
                username="manager_sarah",
                email="sarah@hemut.com",
                password_hash=hash_password("password123"),
                display_name="Sarah Kim",
            ),
            "ops_alex": User(
                username="ops_alex",
                email="alex@hemut.com",
                password_hash=hash_password("password123"),
                display_name="Alex Thompson",
            ),
        }

        for user in users.values():
            db.add(user)
        await db.flush()

        # ── Channels ────────────────────────────────────────────────
        channels = {
            "route-east": Channel(
                name="route-east",
                description="Eastern corridor logistics — I-95, NJ Turnpike routes",
                is_dm=False,
                created_by=users["dispatcher_jane"].id,
            ),
            "warehouse-mumbai": Channel(
                name="warehouse-mumbai",
                description="Mumbai warehouse operations and inventory",
                is_dm=False,
                created_by=users["warehouse_raj"].id,
            ),
            "fleet-maintenance": Channel(
                name="fleet-maintenance",
                description="Vehicle maintenance schedules, breakdowns, repairs",
                is_dm=False,
                created_by=users["manager_sarah"].id,
            ),
            "general": Channel(
                name="general",
                description="General team communication",
                is_dm=False,
                created_by=users["manager_sarah"].id,
            ),
            "urgent-alerts": Channel(
                name="urgent-alerts",
                description="Critical alerts — delays, breakdowns, customs holds",
                is_dm=False,
                created_by=users["manager_sarah"].id,
            ),
        }

        for channel in channels.values():
            db.add(channel)
        await db.flush()

        # ── Memberships ─────────────────────────────────────────────
        # Everyone joins general and urgent-alerts
        all_users = list(users.values())
        for user in all_users:
            for ch_name in ["general", "urgent-alerts"]:
                db.add(Membership(user_id=user.id, channel_id=channels[ch_name].id))

        # Specific channel memberships
        route_east_members = ["dispatcher_jane", "driver_mike", "ops_alex", "manager_sarah"]
        for uname in route_east_members:
            db.add(Membership(user_id=users[uname].id, channel_id=channels["route-east"].id))

        warehouse_members = ["warehouse_raj", "dispatcher_jane", "manager_sarah"]
        for uname in warehouse_members:
            db.add(Membership(user_id=users[uname].id, channel_id=channels["warehouse-mumbai"].id))

        fleet_members = ["driver_mike", "ops_alex", "manager_sarah"]
        for uname in fleet_members:
            db.add(Membership(user_id=users[uname].id, channel_id=channels["fleet-maintenance"].id))

        await db.flush()

        # ── Shipments ───────────────────────────────────────────────
        now = datetime.now(timezone.utc)
        shipments = [
            Shipment(
                tracking_id="HMT-2024-001",
                origin="Newark, NJ",
                destination="Boston, MA",
                status="in_transit",
                eta=now + timedelta(hours=6),
                carrier="FastFreight Express",
                weight_kg="2450",
                items=[
                    {"name": "Auto Parts (SKU: AP-4421)", "qty": 200},
                    {"name": "Brake Pads (SKU: BP-1107)", "qty": 500},
                ],
                notes="Priority shipment. Customer: AutoZone Distribution",
            ),
            Shipment(
                tracking_id="HMT-2024-002",
                origin="Mumbai, India",
                destination="Los Angeles, CA",
                status="customs_hold",
                eta=now + timedelta(days=3),
                carrier="Maersk Line",
                weight_kg="12800",
                items=[
                    {"name": "Textile Rolls (Grade A)", "qty": 150},
                    {"name": "Cotton Fabric Bales", "qty": 80},
                ],
                notes="Held at customs — missing Certificate of Origin. Contact: customs@maersk.com",
            ),
            Shipment(
                tracking_id="HMT-2024-003",
                origin="Chicago, IL",
                destination="Atlanta, GA",
                status="delayed",
                eta=now + timedelta(hours=18),
                carrier="Hemut Fleet #T-207",
                weight_kg="8900",
                items=[
                    {"name": "Industrial Equipment", "qty": 12},
                    {"name": "Steel Components", "qty": 45},
                ],
                notes="Delayed due to weather on I-65. Driver: Mike Rodriguez. Original ETA was 6 hours ago.",
            ),
            Shipment(
                tracking_id="HMT-2024-004",
                origin="Seattle, WA",
                destination="San Francisco, CA",
                status="delivered",
                eta=now - timedelta(hours=2),
                carrier="Hemut Fleet #T-115",
                weight_kg="3200",
                items=[
                    {"name": "Electronics (Fragile)", "qty": 80},
                    {"name": "Computer Monitors", "qty": 40},
                ],
                notes="Delivered successfully. Signed by warehouse mgr. POD #: 44821",
            ),
            Shipment(
                tracking_id="HMT-2024-005",
                origin="Dallas, TX",
                destination="Miami, FL",
                status="pending",
                eta=now + timedelta(days=1),
                carrier="TBD",
                weight_kg="5600",
                items=[
                    {"name": "Pharmaceutical Supplies (Temp-Controlled)", "qty": 300},
                    {"name": "Medical Devices", "qty": 25},
                ],
                notes="Awaiting carrier assignment. Requires temperature-controlled vehicle (2-8°C).",
            ),
            Shipment(
                tracking_id="HMT-2024-006",
                origin="Philadelphia, PA",
                destination="Washington, DC",
                status="in_transit",
                eta=now + timedelta(hours=3),
                carrier="Hemut Fleet #T-302",
                weight_kg="1800",
                items=[
                    {"name": "Office Furniture", "qty": 35},
                    {"name": "Ergonomic Chairs", "qty": 50},
                ],
                notes="Regular delivery. PO#: 78923-DC",
            ),
        ]

        for shipment in shipments:
            db.add(shipment)
        await db.flush()

        # ── Messages ────────────────────────────────────────────────
        base_time = now - timedelta(hours=8)

        route_east_msgs = [
            (users["dispatcher_jane"], "Good morning team! We've got 3 shipments moving on the eastern corridor today.", 0),
            (users["driver_mike"], "I'm at the Newark hub loading HMT-2024-001. Should be on the road by 8 AM.", 15),
            (users["dispatcher_jane"], "Great Mike. That one's priority — AutoZone needs it by 3 PM. ETA looks tight.", 20),
            (users["driver_mike"], "Copy that. I-95 is looking clear on Waze. Should make it with time to spare.", 25),
            (users["ops_alex"], "Heads up — HMT-2024-003 is delayed. Weather on I-65 is causing slowdowns.", 45),
            (users["manager_sarah"], "How bad is the delay on HMT-2024-003? The customer is already asking.", 50),
            (users["ops_alex"], "About 12 hours behind schedule. Mike's truck is safe but stuck near Louisville.", 55),
            (users["dispatcher_jane"], "I'll reach out to the customer. @manager_sarah can you escalate to the regional lead?", 60),
            (users["manager_sarah"], "On it. Let's also check if we can reroute through I-64 as a backup.", 65),
            (users["driver_mike"], "Update from the road: HMT-2024-001 passed the toll plaza. ETA to Boston is 2:30 PM.", 120),
            (users["ops_alex"], "HMT-2024-006 is also in transit — Philly to DC. That one's on schedule.", 130),
            (users["dispatcher_jane"], "Perfect. Let's make sure we get POD confirmation as soon as HMT-2024-001 delivers.", 135),
        ]

        for sender, content, offset_min in route_east_msgs:
            db.add(Message(
                channel_id=channels["route-east"].id,
                sender_id=sender.id,
                content=content,
                message_type="text",
                created_at=base_time + timedelta(minutes=offset_min),
            ))

        warehouse_msgs = [
            (users["warehouse_raj"], "Morning update: HMT-2024-002 is stuck at customs. Missing Certificate of Origin.", 10),
            (users["dispatcher_jane"], "That's the Mumbai textile shipment right? Who's the broker contact?", 15),
            (users["warehouse_raj"], "Yes, 12.8 tons of textiles. Broker is customs@maersk.com. I've sent a follow-up.", 20),
            (users["manager_sarah"], "This is the third time we've had CoO issues with this route. We need a process fix.", 30),
            (users["warehouse_raj"], "Agreed. I'll draft a checklist for the Mumbai team. Also, warehouse capacity is at 82%.", 35),
            (users["dispatcher_jane"], "If HMT-2024-004 clears today, that should free up Bay 7 and 8.", 40),
            (users["warehouse_raj"], "HMT-2024-004 was delivered 2 hours ago! POD confirmed. Bays will be cleared by EOD.", 45),
        ]

        for sender, content, offset_min in warehouse_msgs:
            db.add(Message(
                channel_id=channels["warehouse-mumbai"].id,
                sender_id=sender.id,
                content=content,
                message_type="text",
                created_at=base_time + timedelta(minutes=offset_min),
            ))

        general_msgs = [
            (users["manager_sarah"], "Team standup reminder: We're reviewing Q2 logistics KPIs tomorrow at 10 AM.", 5),
            (users["ops_alex"], "I'll have the fleet utilization report ready by then.", 10),
            (users["warehouse_raj"], "Mumbai warehouse metrics are compiled. Throughput up 15% this quarter! 🎉", 15),
            (users["dispatcher_jane"], "Nice work Raj! Also want to discuss the new routing algorithm pilot.", 20),
            (users["driver_mike"], "Can we also talk about the new rest stop policy? Some of the stops on I-95 have changed.", 30),
        ]

        for sender, content, offset_min in general_msgs:
            db.add(Message(
                channel_id=channels["general"].id,
                sender_id=sender.id,
                content=content,
                message_type="text",
                created_at=base_time + timedelta(minutes=offset_min),
            ))

        urgent_msgs = [
            (users["ops_alex"], "🚨 ALERT: HMT-2024-003 delayed 12+ hours due to severe weather on I-65. Driver is safe.", 40),
            (users["manager_sarah"], "Acknowledged. Customer notification sent. Backup route being evaluated.", 45),
            (users["dispatcher_jane"], "HMT-2024-005 still needs carrier assignment. It's temp-controlled pharma — high priority.", 90),
            (users["manager_sarah"], "Escalating to procurement. We need a reefer truck assigned by EOD.", 95),
        ]

        for sender, content, offset_min in urgent_msgs:
            db.add(Message(
                channel_id=channels["urgent-alerts"].id,
                sender_id=sender.id,
                content=content,
                message_type="text",
                created_at=base_time + timedelta(minutes=offset_min),
            ))

        await db.commit()
        logger.info("Database seeded successfully!")


if __name__ == "__main__":
    asyncio.run(seed_database())
