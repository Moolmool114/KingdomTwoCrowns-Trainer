"""Share the existing workshop queue and detach path for island controls."""
import time

from capacity_restore import wallet_scope as active_scope
from management_build import BuildingTuning
from management_mount import MountSettings
from management_staff import Staffing
from wallet_modes import WalletModes
from workshop_runtime import WorkshopUnavailable


class IslandManagement:
    def __init__(self, game, commerce):
        self.game = game
        self.staff = Staffing(game, commerce)
        self.build = BuildingTuning(game)
        self.mount = MountSettings(game, commerce)
        self.wallet = WalletModes(game, commerce)
        self.due = 0.
        self.staff_due = 0.
        self.future = None
        self.scope = None

    def active(self):
        return bool(self.staff.order or self.staff.pending or self.staff.arrival or
                    self.staff.capacity.records or self.staff.knight_limits.records or
                    self.build.rates or self.build.prices or self.build.worker_speed != 1. or
                    self.build.workers.records or self.mount.fed or self.mount.preferences or
                    self.wallet.scope or self.wallet.pending)

    def cadence(self):
        return .35 if self.build.rates or self.build.worker_speed != 1. or self.mount.fed else 1.

    def step(self):
        game = self.game
        now = time.monotonic()
        if not self.active():
            self.scope = None
            return
        current = active_scope(game)
        if current[-1] is None:
            if self.staff.order:
                self.staff.stop('地图正在切换，自动补员已暂停。')
            return
        if self.scope is None:
            self.scope = current
        elif current != self.scope:
            self.staff.stop('岛屿已变化，自动补员暂停。')
            self.staff.step(now)
            self.staff.capacity.restore()
            self.staff.knight_limits.restore()
            self.staff.marches.clear()
            self.build.close()
            self.mount.close()
            self.wallet.close()
            self.scope = current
            return
        if self.wallet.pending:
            return
        if now >= self.staff_due:
            self.staff_due = now + 1.
            self.staff.step(now)
        if game.is_gameplay_ready():
            self.build.step()
            self.mount.step()

    def close(self):
        self.staff.close()
        self.build.close()
        self.mount.close()
        self.wallet.close()
        self.scope = None
