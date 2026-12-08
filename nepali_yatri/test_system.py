"""
Tests for Nepali Yatri.  Run with:  python test_system.py
Each test uses its own temporary database so the real taxi_booking.db is never touched.
"""
import os
import tempfile
import unittest
from datetime import datetime

import main

main.PBKDF2_ROUNDS = 1_000   # keep the tests quick (the real app uses 600,000)


class FareAndHelperTests(unittest.TestCase):
    def test_password_hash_is_salted_and_checks_out(self):
        h1 = main.hash_password("secret1")
        h2 = main.hash_password("secret1")
        self.assertNotEqual(h1, h2)                  # different salts
        self.assertTrue(main.check_password("secret1", h1))
        self.assertFalse(main.check_password("wrong", h1))

    def test_distance_is_symmetric_and_positive(self):
        a = main.estimate_distance("Thamel", "Tribhuvan Airport")
        b = main.estimate_distance("Tribhuvan Airport", "Thamel")
        self.assertEqual(a, b)
        self.assertGreater(a, 0)

    def test_minimum_fare_applies_to_short_trips(self):
        self.assertEqual(main.calculate_fare("Mini Taxi", 0.5), 150)

    def test_fare_for_normal_trip(self):
        # 120 + 10 * 45 = 570
        self.assertEqual(main.calculate_fare("Standard Sedan", 10), 570)

    def test_night_surcharge(self):
        day = main.calculate_fare("Standard Sedan", 10, datetime(2026, 1, 1, 14, 0))
        night = main.calculate_fare("Standard Sedan", 10, datetime(2026, 1, 1, 23, 0))
        self.assertEqual(day, 570)
        self.assertEqual(night, 685)                 # 570 * 1.2 = 684 -> nearest 5

    def test_validators(self):
        self.assertTrue(main.valid_phone("9841234567"))
        self.assertFalse(main.valid_phone("98-41"))
        self.assertTrue(main.valid_username("ram_01"))
        self.assertFalse(main.valid_username("a b"))


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.db = main.Database(self.path)
        self.cust = self.db.login("customer1", "pass123", "Customer")[0]["id"]
        self.cust2 = self.db.login("customer2", "pass123", "Customer")[0]["id"]
        self.drv1 = self.db.login("driver1", "pass123", "Driver")[0]["id"]
        self.drv2 = self.db.login("driver2", "pass123", "Driver")[0]["id"]

    def tearDown(self):
        os.remove(self.path)

    # --- accounts ---
    def test_seed_data(self):
        roles = [u["role"] for u in self.db.get_all_users()]
        self.assertEqual(roles.count("Admin"), 1)
        self.assertEqual(roles.count("Driver"), 2)
        self.assertEqual(roles.count("Customer"), 2)
        self.assertGreaterEqual(len(self.db.all_bookings()), 3)

    def test_login_success_and_wrong_password(self):
        user, err = self.db.login("admin", "admin123", "Admin")
        self.assertIsNone(err)
        self.assertEqual(user["role"], "Admin")
        user, err = self.db.login("admin", "nope", "Admin")
        self.assertIsNone(user)
        self.assertIn("Wrong", err)

    def test_login_with_wrong_role_is_refused(self):
        user, err = self.db.login("customer1", "pass123", "Admin")
        self.assertIsNone(user)
        self.assertIn("Customer", err)

    def test_register_and_duplicate(self):
        self.assertTrue(self.db.register("newuser", "abcdef", "New User", "9800000000", "Customer"))
        self.assertFalse(self.db.register("newuser", "abcdef", "Other", "9800000001", "Customer"))

    def test_cannot_register_as_admin(self):
        self.assertFalse(self.db.register("sneaky", "abcdef", "Sneaky", "9800000000", "Admin"))

    def test_disabled_user_cannot_login(self):
        self.db.set_user_active(self.cust, False)
        user, err = self.db.login("customer1", "pass123", "Customer")
        self.assertIsNone(user)
        self.assertIn("disabled", err)

    def test_admin_cannot_be_disabled(self):
        admin_id = self.db.login("admin", "admin123", "Admin")[0]["id"]
        self.assertFalse(self.db.set_user_active(admin_id, False))

    # --- booking flow ---
    def test_full_booking_flow(self):
        bid = self.db.create_booking(self.cust, "Thamel", "Koteshwor", "Mini Taxi")
        self.assertIn(bid, [r[0] for r in self.db.pending_bookings()])

        ok, _ = self.db.accept_booking(bid, self.drv1)
        self.assertTrue(ok)
        self.assertNotIn(bid, [r[0] for r in self.db.pending_bookings()])

        self.assertTrue(self.db.complete_booking(bid, self.drv1))
        self.assertTrue(self.db.rate_booking(bid, self.cust, 5))

    def test_booking_fare_is_calculated_by_the_system(self):
        bid = self.db.create_booking(self.cust, "Thamel", "Tribhuvan Airport", "Comfort SUV")
        row = [r for r in self.db.customer_bookings(self.cust) if r[0] == bid][0]
        self.assertGreater(row["fare"], 300)
        self.assertEqual(row["status"], "Pending")

    def test_customer_can_cancel_only_pending(self):
        bid = self.db.create_booking(self.cust, "Thamel", "Kalanki", "Mini Taxi")
        self.assertTrue(self.db.cancel_booking(bid, self.cust))
        self.assertFalse(self.db.cancel_booking(bid, self.cust))     # already cancelled

        bid2 = self.db.create_booking(self.cust, "Thamel", "Kalanki", "Mini Taxi")
        self.db.accept_booking(bid2, self.drv1)
        self.assertFalse(self.db.cancel_booking(bid2, self.cust))    # accepted now

    def test_customer_cannot_cancel_someone_elses_booking(self):
        bid = self.db.create_booking(self.cust, "Thamel", "Kalanki", "Mini Taxi")
        self.assertFalse(self.db.cancel_booking(bid, self.cust2))

    def test_two_drivers_cannot_take_same_ride(self):
        bid = self.db.create_booking(self.cust, "Thamel", "Lagankhel", "Standard Sedan")
        ok1, _ = self.db.accept_booking(bid, self.drv1)
        ok2, _ = self.db.accept_booking(bid, self.drv2)
        self.assertTrue(ok1)
        self.assertFalse(ok2)

    def test_driver_with_active_ride_cannot_accept_another(self):
        b1 = self.db.create_booking(self.cust, "Thamel", "Lagankhel", "Mini Taxi")
        b2 = self.db.create_booking(self.cust, "Kalanki", "Koteshwor", "Mini Taxi")
        self.assertTrue(self.db.accept_booking(b1, self.drv1)[0])
        ok, msg = self.db.accept_booking(b2, self.drv1)
        self.assertFalse(ok)
        self.assertIn("current ride", msg)

    def test_only_assigned_driver_can_complete(self):
        bid = self.db.create_booking(self.cust, "Thamel", "Lagankhel", "Mini Taxi")
        self.db.accept_booking(bid, self.drv1)
        self.assertFalse(self.db.complete_booking(bid, self.drv2))
        self.assertTrue(self.db.complete_booking(bid, self.drv1))

    def test_rating_rules(self):
        bid = self.db.create_booking(self.cust, "Thamel", "Lagankhel", "Mini Taxi")
        self.assertFalse(self.db.rate_booking(bid, self.cust, 5))    # not completed yet
        self.db.accept_booking(bid, self.drv1)
        self.db.complete_booking(bid, self.drv1)
        self.assertFalse(self.db.rate_booking(bid, self.cust, 9))    # out of range
        self.assertFalse(self.db.rate_booking(bid, self.cust2, 4))   # not their ride
        self.assertTrue(self.db.rate_booking(bid, self.cust, 4))
        self.assertFalse(self.db.rate_booking(bid, self.cust, 1))    # only once

    def test_admin_stats_and_filter(self):
        before = self.db.stats()
        bid = self.db.create_booking(self.cust, "Thamel", "Kalanki", "Mini Taxi")
        self.db.accept_booking(bid, self.drv1)
        self.db.complete_booking(bid, self.drv1)
        after = self.db.stats()
        self.assertEqual(after["total"], before["total"] + 1)
        self.assertEqual(after["completed"], before["completed"] + 1)
        self.assertGreater(after["revenue"], before["revenue"])
        self.assertTrue(all(r["status"] == "Completed" for r in self.db.all_bookings("Completed")))

    def test_driver_earnings(self):
        start = self.db.driver_earnings(self.drv1)
        bid = self.db.create_booking(self.cust, "Thamel", "Kalanki", "Mini Taxi")
        self.db.accept_booking(bid, self.drv1)
        self.db.complete_booking(bid, self.drv1)
        self.assertGreater(self.db.driver_earnings(self.drv1), start)

    def test_admin_can_cancel_accepted_but_not_completed(self):
        bid = self.db.create_booking(self.cust, "Thamel", "Kalanki", "Mini Taxi")
        self.db.accept_booking(bid, self.drv1)
        self.assertTrue(self.db.admin_cancel_booking(bid))
        bid2 = self.db.create_booking(self.cust, "Thamel", "Kalanki", "Mini Taxi")
        self.db.accept_booking(bid2, self.drv1)
        self.db.complete_booking(bid2, self.drv1)
        self.assertFalse(self.db.admin_cancel_booking(bid2))


if __name__ == "__main__":
    unittest.main(verbosity=2)
