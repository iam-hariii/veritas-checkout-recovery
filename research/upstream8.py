"""Run the actual pytest module plus an unmodified draft in a disposable API container."""
from pathlib import Path
import subprocess

root = Path(__file__).resolve().parent
tests = "saleor/graphql/product/tests/mutations/"
draft = tests + "test_variant_availability_contention.py"
original = tests + "test_variant_channel_listing_availability_update.py"
cmd = ["docker", "compose", "-f", str(root / ".phase6.yaml"), "run", "--rm",
       "--no-deps", "--pull", "never", "-T", "api", "sh", "-ec",
       f"test ! -e {draft} && cat > {draft} && exec python -m pytest --reuse-db -n0 --allow-hosts=db,cache,127.0.0.1,::1 -v -ra --maxfail=2 {original} {draft}"]
subprocess.run(cmd, input=(root / "test_variant_availability_contention.py.txt").read_bytes(), check=True)

