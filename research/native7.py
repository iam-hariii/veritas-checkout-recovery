from saleor.graphql.product.mutations.channels import ProductVariantChannelListingAvailabilityUpdate as Toggle
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import time


def hold_unavailable(ready, waiting_pid):
    db = connections["default"]
    try:
        with transaction.atomic():
            assert Listing.objects.filter(pk=row.pk).update(is_available_for_purchase=False) == 1
            with db.cursor() as cur:
                cur.execute("SELECT pg_backend_pid()")
                pid = cur.fetchone()[0]
                ready.set()
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    cur.execute("SELECT pg_blocking_pids(%s)", [waiting_pid])
                    if pid in cur.fetchone()[0]:
                        return pid
                    time.sleep(.005)
                raise RuntimeError("Native listing lock not observed")
    finally:
        db.close()


with ThreadPoolExecutor(max_workers=1) as executor:
    for requested in (True, False):
        set_flag(True)
        variant = row.variant
        with connections["default"].cursor() as cur:
            cur.execute("SELECT pg_backend_pid()")
            waiting_pid = cur.fetchone()[0]
        ready = Event()
        holder = executor.submit(hold_unavailable, ready, waiting_pid)
        if not ready.wait(12):
            holder.result()
            raise RuntimeError("Missing native writer")
        with transaction.atomic():
            updates = Toggle.get_listings_to_update(variant, {
                row.channel_id: {"is_available_for_purchase": requested}
            })
            if updates:
                Listing.objects.bulk_update(updates, ["is_available_for_purchase"])
        blocker = holder.result()
        assert len(updates) == int(requested)
        print("VERITAS "+json.dumps(dict(native=requested, changes=len(updates),
              blocker=blocker, waiting=waiting_pid, after=inspect_state(requested))),flush=True)

