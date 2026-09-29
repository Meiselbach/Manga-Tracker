from .models import Friendship


def pending_requests(request):
    if not request.user.is_authenticated:
        return {}
    return {"pending_request_count": Friendship.objects.pending().filter(to_user=request.user).count()}
