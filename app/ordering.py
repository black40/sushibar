def move(items: list, item_id: int, direction: str) -> bool:
    """Міняє елемент місцями із сусідом («up» чи «down») і перенумеровує position = 0..n-1.

    items — список у поточному порядку показу. Повертає False, якщо такого елемента немає."""
    idx = next((i for i, x in enumerate(items) if x.id == item_id), None)
    if idx is None:
        return False
    j = idx - 1 if direction == "up" else idx + 1
    if 0 <= j < len(items):
        items[idx], items[j] = items[j], items[idx]
    for i, x in enumerate(items):
        x.position = i
    return True
