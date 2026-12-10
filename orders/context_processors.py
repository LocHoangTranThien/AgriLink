from orders.models import Cart


def cart_summary(request):
    count = 0
    if request.user.is_authenticated:
        cart = Cart.objects.filter(user=request.user).prefetch_related("items").first()
        if cart:
            count = sum(item.quantity for item in cart.items.all())
    return {"cart_total_bags": count}
