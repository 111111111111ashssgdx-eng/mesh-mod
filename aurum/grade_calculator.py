from decimal import Decimal, ROUND_CEILING


def number(value):
    try:
        result = Decimal(str(value))

        if not result.is_finite():
            raise ValueError

        return result

    except Exception:
        raise ValueError("Некорректное число.")


def normalize(marks):
    result = []

    for value, weight in marks:
        value = number(value)
        weight = number(weight)

        if not Decimal("1") <= value <= Decimal("5"):
            raise ValueError("Оценка должна быть от 1 до 5.")

        if weight <= 0:
            raise ValueError("Вес должен быть положительным.")

        result.append((value, weight))

    return result


def weighted_average(marks):
    marks = normalize(marks)

    if not marks:
        return None

    total_score = sum(
        value * weight
        for value, weight in marks
    )

    total_weight = sum(
        weight
        for _, weight in marks
    )

    return total_score / total_weight


def grades_needed(marks, target, new_grade=5, new_weight=1):
    marks = normalize(marks)

    target = number(target)
    new_grade = number(new_grade)
    new_weight = number(new_weight)

    if not 1 <= target <= 5:
        raise ValueError("Цель должна быть от 1 до 5.")

    if not 1 <= new_grade <= 5 or new_weight <= 0:
        raise ValueError("Некорректная новая оценка.")

    if not marks:
        return None

    average = weighted_average(marks)

    if average >= target:
        return 0

    if new_grade <= target:
        return None

    total_weight = sum(weight for _, weight in marks)

    total_score = sum(
        value * weight
        for value, weight in marks
    )

    count = (
        (target * total_weight - total_score)
        / (new_weight * (new_grade - target))
    )

    return int(
        count.to_integral_value(
            rounding=ROUND_CEILING
        )
    )


def outcome_matrix(marks, target=4.5):
    marks = list(marks)

    return [
        {
            "grade": grade,
            "weight": weight,
            "needed": grades_needed(
                marks,
                target,
                grade,
                weight,
            ),
        }
        for grade in (5, 4, 3)
        for weight in (1, 2, 3)
    ]


def grade_label(value, weight):
    if weight <= 1:
        return str(value)

    translation = str.maketrans(
        "0123456789",
        "₀₁₂₃₄₅₆₇₈₉",
    )

    return str(value) + str(weight).translate(translation)
