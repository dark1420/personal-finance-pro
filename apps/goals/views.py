from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST

from apps.core.utils import delete_object, modal_form

from .forms import ContributionForm, GoalForm
from .models import Goal, GoalContribution


def goal_list(request):
    goals = list(Goal.objects.prefetch_related("contributions"))
    active = [g for g in goals if not g.is_done]
    done = [g for g in goals if g.is_done]
    return render(request, "goals/list.html", {"active": active, "done": done})


def goal_detail(request, pk):
    goal = get_object_or_404(Goal.objects.prefetch_related("contributions"), pk=pk)
    return render(request, "goals/detail.html", {"goal": goal, "contributions": goal.contributions.all()})


def goal_add(request):
    from apps.core.services import Converter
    return modal_form(request, GoalForm, title="Новая цель", success="Цель создана",
                      initial={"currency": Converter().base, "icon": "target", "color": "#635BFF"})


def goal_edit(request, pk):
    return modal_form(request, GoalForm, instance=get_object_or_404(Goal, pk=pk), title="Редактирование цели",
                      success="Цель сохранена")


@require_POST
def goal_delete(request, pk):
    return delete_object(request, get_object_or_404(Goal, pk=pk), "Цель удалена")


def contribution_add(request, pk):
    goal = get_object_or_404(Goal.objects.prefetch_related("contributions"), pk=pk)
    initial = {"kind": request.GET.get("kind", "deposit")}
    return modal_form(request, ContributionForm, title=f"Пополнение цели «{goal.name}»", initial=initial,
                      success="Записано", form_kwargs={"goal": goal})


def contribution_edit(request, pk):
    obj = get_object_or_404(GoalContribution.objects.select_related("goal"), pk=pk)
    return modal_form(request, ContributionForm, instance=obj, title="Редактирование записи",
                      success="Запись сохранена")


@require_POST
def contribution_delete(request, pk):
    return delete_object(request, get_object_or_404(GoalContribution, pk=pk), "Запись удалена")
