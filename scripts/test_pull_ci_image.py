import subprocess
import unittest
from unittest.mock import call, patch

from pull_ci_image import pull_image, sources

ECR = "public.ecr.aws/docker/library/postgres:17"
HUB = "docker.io/library/postgres:17"


class PullImageTests(unittest.TestCase):
    @patch("pull_ci_image.time.sleep")
    @patch("pull_ci_image.subprocess.run")
    def test_success_without_retry(self, run, sleep):
        pull_image("image:17")
        run.assert_called_once_with(["docker", "pull", "image:17"], check=True, timeout=120)
        sleep.assert_not_called()

    @patch("pull_ci_image.time.sleep")
    @patch("pull_ci_image.subprocess.run")
    def test_transient_errors_retry(self, run, sleep):
        run.side_effect = [
            subprocess.CalledProcessError(1, "docker"),
            subprocess.TimeoutExpired("docker", 120),
            None,
        ]
        pull_image("image:17")
        self.assertEqual(run.call_count, 3)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [10, 20])

    @patch("pull_ci_image.time.sleep")
    @patch("pull_ci_image.subprocess.run")
    def test_permanent_failure_is_not_ignored(self, run, sleep):
        run.side_effect = subprocess.CalledProcessError(1, "docker")
        with self.assertRaisesRegex(RuntimeError, "after 4 attempts"):
            pull_image("image:17")
        self.assertEqual(run.call_count, 4)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [10, 20, 40])

    def test_fallback_only_for_ecr_official_images(self):
        self.assertEqual(sources(ECR), [ECR, HUB])
        self.assertEqual(sources("image:17"), ["image:17"])
        pinned = "ghcr.io/gitleaks/gitleaks:v8.24.3@sha256:" + "0" * 64
        self.assertEqual(sources(pinned), [pinned])
        self.assertEqual(sources(ECR + "@sha256:" + "0" * 64), [ECR + "@sha256:" + "0" * 64])

    @patch("pull_ci_image.time.sleep")
    @patch("pull_ci_image.subprocess.run")
    def test_ecr_failure_uses_docker_hub_under_same_name(self, run, sleep):
        run.side_effect = [subprocess.CalledProcessError(1, "docker"), None, None]
        pull_image(ECR)
        self.assertEqual(run.call_args_list, [
            call(["docker", "pull", ECR], check=True, timeout=120),
            call(["docker", "pull", HUB], check=True, timeout=120),
            call(["docker", "tag", HUB, ECR], check=True, timeout=30),
        ])
        sleep.assert_not_called()

    @patch("pull_ci_image.time.sleep")
    @patch("pull_ci_image.subprocess.run")
    def test_both_sources_failing_is_not_ignored(self, run, sleep):
        run.side_effect = subprocess.CalledProcessError(1, "docker")
        with self.assertRaisesRegex(RuntimeError, "after 4 attempts from .*ecr.*docker.io"):
            pull_image(ECR)
        self.assertEqual(run.call_count, 8)
        self.assertEqual(sleep.call_count, 3)


if __name__ == "__main__":
    unittest.main()
