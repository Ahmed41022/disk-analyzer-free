"""Safety plans and confirmed filesystem actions."""

from dafree.actions.delete import ActionProgress, ActionReport, execute_delete
from dafree.actions.move import execute_move
from dafree.actions.plan import DeleteMode, DeletePlan, MovePlan, PlanItem, plan_delete, plan_move
from dafree.actions.protect import BlockReason, ProtectedPaths

__all__ = [
    "ActionProgress",
    "ActionReport",
    "BlockReason",
    "DeleteMode",
    "DeletePlan",
    "MovePlan",
    "PlanItem",
    "ProtectedPaths",
    "execute_delete",
    "execute_move",
    "plan_delete",
    "plan_move",
]
