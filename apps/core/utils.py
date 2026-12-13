"""Общие помощники для модальных форм и удаления."""
from django.contrib import messages
from django.db.models import ProtectedError
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme


def is_ajax(request) -> bool:
    return request.headers.get("X-Requested-With") == "XMLHttpRequest"


def safe_next(request, default="core:dashboard"):
    nxt = request.POST.get("next") or request.GET.get("next") or request.META.get("HTTP_REFERER")
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
        return nxt
    return default


def modal_form(request, form_class, *, instance=None, title, submit="Сохранить", success=None,
               initial=None, after_save=None, form_kwargs=None, size="md", extra=None):
    """Универсальное представление формы: модальное окно (AJAX) или обычная страница.

    GET  -> HTML формы. POST valid -> JSON {ok: true} (или redirect без AJAX); invalid -> форма с ошибками (422).
    """
    kwargs = dict(form_kwargs or {})
    ctx = {"title": title, "submit": submit, "size": size, "action": request.get_full_path(), **(extra or {})}
    if request.method == "POST":
        form = form_class(request.POST, request.FILES, instance=instance, **kwargs)
        if form.is_valid():
            obj = form.save()
            if after_save:
                after_save(obj, form)
            if success:
                messages.success(request, success)
            if is_ajax(request):
                return JsonResponse({"ok": True})
            return redirect(safe_next(request))
        ctx["form"] = form
        if is_ajax(request):
            return render(request, "core/_modal_form.html", ctx, status=422)
        return render(request, "core/form_page.html", ctx, status=422)
    form = form_class(instance=instance, initial=initial, **kwargs)
    ctx["form"] = form
    if is_ajax(request):
        return render(request, "core/_modal_form.html", ctx)
    return render(request, "core/form_page.html", ctx)


def delete_object(request, obj, success="Удалено", protected_msg="Нельзя удалить: объект используется."):
    """POST-удаление; всегда JSON для AJAX."""
    if request.method != "POST":
        return JsonResponse({"ok": False, "error": "Только POST"}, status=405)
    try:
        obj.delete()
    except ProtectedError:
        if is_ajax(request):
            return JsonResponse({"ok": False, "error": protected_msg}, status=409)
        messages.error(request, protected_msg)
        return redirect(safe_next(request))
    messages.success(request, success)
    if is_ajax(request):
        return JsonResponse({"ok": True})
    return redirect(safe_next(request))
