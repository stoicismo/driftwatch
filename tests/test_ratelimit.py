import unittest

from driftwatch.ratelimit import PerHostRateLimiter


class FakeClock:
    def __init__(self):
        self.now = 100.0
        self.sleeps = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


class RateLimiterTests(unittest.TestCase):
    def test_first_request_is_immediate(self):
        clock = FakeClock()
        limiter = PerHostRateLimiter(2.0, clock=clock, sleep=clock.sleep)
        limiter.wait("example.com")
        self.assertEqual(clock.sleeps, [])

    def test_second_request_to_same_host_waits(self):
        clock = FakeClock()
        limiter = PerHostRateLimiter(2.0, clock=clock, sleep=clock.sleep)
        limiter.wait("example.com")
        limiter.wait("example.com")
        self.assertEqual(clock.sleeps, [2.0])

    def test_other_host_not_delayed(self):
        clock = FakeClock()
        limiter = PerHostRateLimiter(2.0, clock=clock, sleep=clock.sleep)
        limiter.wait("example.com")
        limiter.wait("other.example")
        self.assertEqual(clock.sleeps, [])

    def test_crawl_delay_can_raise_interval(self):
        clock = FakeClock()
        limiter = PerHostRateLimiter(0.5, clock=clock, sleep=clock.sleep)
        limiter.wait("example.com", min_interval_seconds=5.0)
        limiter.wait("example.com", min_interval_seconds=5.0)
        self.assertEqual(clock.sleeps, [5.0])

    def test_zero_interval_never_sleeps(self):
        clock = FakeClock()
        limiter = PerHostRateLimiter(0.0, clock=clock, sleep=clock.sleep)
        for _ in range(3):
            limiter.wait("example.com")
        self.assertEqual(clock.sleeps, [])


if __name__ == "__main__":
    unittest.main()
