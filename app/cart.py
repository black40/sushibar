from fastapi import Request


def get_cart(request: Request) -> dict[int, int]:
    out = {}
    for k, v in (request.session.get("cart") or {}).items():
        try:
            i, q = int(k), int(v)
        except (TypeError, ValueError):
            continue
        if i > 0 and 0 < q <= 99:
            out[i] = q
    return out


def save_cart(request: Request, cart: dict[int, int]):
    request.session["cart"] = {str(i): q for i, q in cart.items()}
