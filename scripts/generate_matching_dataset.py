import json
import random
import re

from collections import Counter
from pathlib import Path

from app.schemas.product import Product

from app.matching.models import MatchStatus

from app.matching.normalizer import (
    normalize_description,
    normalize_unit,
)

from app.evaluation.matching_models import (
    DatasetSplit,
    EvaluationCategory,
    MatchingEvaluationCase,
)


RANDOM_SEED = 42

CALIBRATION_RATIO = 0.40

CALIBRATION_CASES_PER_CATEGORY = 20

TEST_CASES_PER_CATEGORY = 30

CATALOG_SIZE = 5


PRODUCTS_PATH = Path(
    "data/synthetic/products.json"
)

OUTPUT_DIR = Path(
    "data/evaluation/matching"
)

ABBREVIATIONS = {
    "network adapter": "NIC",
    "network interface card": "NIC",
    "solid state drive": "SSD",
    "hard disk drive": "HDD",
    "central processing unit": "CPU",
    "graphics processing unit": "GPU",
    "power supply unit": "PSU",
    "random access memory": "RAM",
    "keyboard": "KBD",
    "monitor": "MON",
    "printer": "PRN",
    "adapter": "ADPTR",
    "battery": "BATT",
    "cable": "CBL",
}


SYNONYMS = {
    "mouse": "pointing device",
    "monitor": "display",
    "keyboard": "typing device",
    "network adapter": "network interface card",
    "ssd": "solid state drive",
    "hdd": "hard disk drive",
    "desk": "workstation table",
    "chair": "seat",
    "headphones": "audio headset",
    "webcam": "video camera",
    "router": "network router",
    "printer": "printing device",
    "battery": "power cell",
    "gpu": "graphics processing unit",
    "cpu": "central processing unit",
}


UNRELATED_DESCRIPTIONS = [
    "Industrial Hydraulic Pump",
    "Organic Cotton Fabric",
    "Commercial Baking Oven",
    "Agricultural Irrigation Valve",
    "Ceramic Floor Tile",
    "Automotive Brake Rotor",
    "Stainless Steel Kitchen Sink",
    "Industrial Welding Machine",
    "Laboratory Glass Beaker",
    "Heavy Duty Excavator Bucket",
]

def load_products() -> list[Product]:

    with PRODUCTS_PATH.open(
        encoding="utf-8"
    ) as file:

        records = json.load(file)

    products = [
        Product.model_validate(record)
        for record in records
    ]

    if not products:

        raise ValueError(
            "Product catalog is empty."
        )

    product_ids = [
        product.product_id
        for product in products
    ]

    if len(product_ids) != len(set(product_ids)):

        raise ValueError(
            "Duplicate product IDs found."
        )

    return products


def split_products(
    products: list[Product],
    rng: random.Random,
) -> tuple[list[Product], list[Product]]:

    shuffled = sorted(
        products,
        key=lambda product: product.product_id,
    )

    rng.shuffle(shuffled)

    split_index = int(
        len(shuffled) * CALIBRATION_RATIO
    )

    calibration = shuffled[:split_index]

    test = shuffled[split_index:]

    if (
        len(calibration) < CATALOG_SIZE
        or len(test) < CATALOG_SIZE
    ):

        raise ValueError(
            "Insufficient products for dataset splitting."
        )

    return calibration, test

def replace_known_term(
    description: str,
    replacements: dict[str, str],
) -> str | None:

    for term in sorted(
        replacements,
        key=len,
        reverse=True,
    ):

        pattern = (
            r"\b"
            + re.escape(term)
            + r"\b"
        )

        if re.search(
            pattern,
            description,
            flags=re.IGNORECASE,
        ):

            transformed = re.sub(
                pattern,
                replacements[term],
                description,
                count=1,
                flags=re.IGNORECASE,
            )

            if (
                normalize_description(transformed)
                != normalize_description(description)
            ):

                return transformed

    return None


def introduce_typo(
    description: str,
    rng: random.Random,
) -> str | None:

    positions = [
        index
        for index in range(len(description) - 1)
        if (
            description[index].isalpha()
            and description[index + 1].isalpha()
            and description[index].lower()
            != description[index + 1].lower()
        )
    ]

    if not positions:
        return None

    index = rng.choice(positions)

    characters = list(description)

    characters[index], characters[index + 1] = (
        characters[index + 1],
        characters[index],
    )

    return "".join(characters)


def reorder_words(
    description: str,
) -> str | None:

    words = description.split()

    if len(words) < 2:
        return None

    transformed = " ".join(
        words[1:] + words[:1]
    )

    if transformed == description:
        return None

    return transformed


def change_formatting(
    description: str,
    rng: random.Random,
) -> str:

    transformations = [
        description.upper(),
        description.lower(),
        description.replace(" ", "_"),
        description.replace(" ", " - "),
        "  ".join(description.split()),
    ]

    alternatives = [
        value
        for value in transformations
        if value != description
    ]

    if not alternatives:

        return f" {description} "

    return rng.choice(alternatives)


def add_extra_words(
    description: str,
    rng: random.Random,
) -> str:

    templates = [
        "Premium {}",
        "{} Standard Item",
        "New {}",
        "{} Supplier Stock",
        "{} Original Product",
    ]

    return rng.choice(templates).format(
        description
    )

def build_candidate_catalog(
    target: Product,
    products: list[Product],
    rng: random.Random,
    include_target: bool = True,
) -> list[Product]:

    compatible_products = [
        product
        for product in products
        if (
            product.product_id != target.product_id
            and normalize_unit(product.unit_of_measure)
            == normalize_unit(target.unit_of_measure)
        )
    ]

    same_category = [
        product
        for product in compatible_products
        if (
            target.category is not None
            and product.category == target.category
        )
    ]

    other_products = [
        product
        for product in compatible_products
        if product not in same_category
    ]

    rng.shuffle(same_category)

    rng.shuffle(other_products)

    distractors = (
        same_category + other_products
    )

    candidates = (
        [target] if include_target else []
    )

    remaining_slots = (
        CATALOG_SIZE - len(candidates)
    )

    candidates.extend(
        distractors[:remaining_slots]
    )

    if len(candidates) < 2:

        raise ValueError(
            "Insufficient compatible candidates."
        )

    rng.shuffle(candidates)

    return candidates

POSITIVE_CATEGORIES = {
    EvaluationCategory.EXACT_ID,
    EvaluationCategory.EXACT_DESCRIPTION,
    EvaluationCategory.FORMATTING_VARIATION,
    EvaluationCategory.TYPOGRAPHICAL_ERROR,
    EvaluationCategory.WORD_REORDERING,
    EvaluationCategory.ABBREVIATION,
    EvaluationCategory.SYNONYM,
    EvaluationCategory.ADDITIONAL_WORDS,
}


def generate_positive_query(
    product: Product,
    category: EvaluationCategory,
    rng: random.Random,
) -> tuple[str, str | None] | None:

    name = product.product_name

    if category == EvaluationCategory.EXACT_ID:

        return name, product.product_id

    if category == EvaluationCategory.EXACT_DESCRIPTION:

        return name, None

    if category == EvaluationCategory.FORMATTING_VARIATION:

        return change_formatting(name, rng), None

    if category == EvaluationCategory.TYPOGRAPHICAL_ERROR:

        transformed = introduce_typo(name, rng)

    elif category == EvaluationCategory.WORD_REORDERING:

        transformed = reorder_words(name)

    elif category == EvaluationCategory.ABBREVIATION:

        transformed = replace_known_term(
            name,
            ABBREVIATIONS,
        )

    elif category == EvaluationCategory.SYNONYM:

        transformed = replace_known_term(
            name,
            SYNONYMS,
        )

    elif category == EvaluationCategory.ADDITIONAL_WORDS:

        transformed = add_extra_words(name, rng)

    else:

        raise ValueError(
            f"Unsupported positive category: {category}"
        )

    if transformed is None:
        return None

    return transformed, None


def create_positive_case(
    case_id: str,
    category: EvaluationCategory,
    split: DatasetSplit,
    target: Product,
    products: list[Product],
    rng: random.Random,
) -> MatchingEvaluationCase | None:

    query = generate_positive_query(
        target,
        category,
        rng,
    )

    if query is None:
        return None

    description, product_id = query

    candidates = build_candidate_catalog(
        target,
        products,
        rng,
    )

    normalized_target = normalize_description(
        target.product_name
    )

    # Avoid identical product descriptions in
    # cases labelled as uniquely matchable.
    for candidate in candidates:

        if candidate.product_id == target.product_id:
            continue

        if (
            normalize_description(candidate.product_name)
            == normalized_target
        ):

            return None

        if (
            normalize_description(candidate.product_name)
            == normalize_description(description)
        ):

            return None

    return MatchingEvaluationCase(
        case_id=case_id,
        category=category,
        split=split,
        query_description=description,
        query_product_id=product_id,
        unit_of_measure=target.unit_of_measure,
        candidate_products=candidates,
        ground_truth_product_id=target.product_id,
        expected_product_id=target.product_id,
        expected_status=MatchStatus.MATCHED,
        notes="Authorized product with description variation.",
    )

def create_numeric_conflict_case(
    case_id: str,
    split: DatasetSplit,
    target: Product,
    products: list[Product],
    rng: random.Random,
) -> MatchingEvaluationCase:

    specification_pairs = [
        ("Model 100", "Model 200"),
        ("Version 2", "Version 3"),
        ("Series 500", "Series 250"),
        ("Model 810", "Model 820"),
    ]

    correct_spec, incorrect_spec = rng.choice(
        specification_pairs
    )

    catalog_product = target.model_copy(
        update={
            "product_name": (
                f"{target.product_name} {correct_spec}"
            )
        }
    )

    candidates = build_candidate_catalog(
        catalog_product,
        products,
        rng,
    )

    return MatchingEvaluationCase(
        case_id=case_id,
        category=EvaluationCategory.NUMERIC_CONFLICT,
        split=split,
        query_description=(
            f"{target.product_name} {incorrect_spec}"
        ),
        query_product_id=target.product_id,
        unit_of_measure=target.unit_of_measure,
        candidate_products=candidates,
        ground_truth_product_id=target.product_id,
        expected_product_id=None,
        expected_status=MatchStatus.REVIEW_REQUIRED,
        notes="Explicit product ID with conflicting specification.",
    )

def create_ambiguous_case(
    case_id: str,
    split: DatasetSplit,
    target: Product,
    products: list[Product],
    rng: random.Random,
) -> MatchingEvaluationCase:

    candidates = build_candidate_catalog(
        target,
        products,
        rng,
    )

    conflicting_product = next(
        product
        for product in candidates
        if product.product_id != target.product_id
    )

    ambiguous_product = conflicting_product.model_copy(
        update={
            "product_name": target.product_name,
        }
    )

    candidates = [
        ambiguous_product
        if product.product_id == conflicting_product.product_id
        else product
        for product in candidates
    ]

    return MatchingEvaluationCase(
        case_id=case_id,
        category=EvaluationCategory.AMBIGUOUS_DESCRIPTION,
        split=split,
        query_description=target.product_name,
        query_product_id=None,
        unit_of_measure=target.unit_of_measure,
        candidate_products=candidates,
        ground_truth_product_id=None,
        expected_product_id=None,
        expected_status=MatchStatus.REVIEW_REQUIRED,
        notes="Two authorized products share the same description.",
    )

def create_unauthorized_case(
    case_id: str,
    split: DatasetSplit,
    target: Product,
    products: list[Product],
    rng: random.Random,
) -> MatchingEvaluationCase:

    candidates = build_candidate_catalog(
        target,
        products,
        rng,
        include_target=False,
    )

    return MatchingEvaluationCase(
        case_id=case_id,
        category=EvaluationCategory.UNAUTHORIZED_PRODUCT_ID,
        split=split,
        query_description=target.product_name,
        query_product_id=target.product_id,
        unit_of_measure=target.unit_of_measure,
        candidate_products=candidates,
        ground_truth_product_id=target.product_id,
        expected_product_id=None,
        expected_status=MatchStatus.REVIEW_REQUIRED,
        notes="Known product is absent from the authorized catalog.",
    )

def create_unrelated_case(
    case_id: str,
    split: DatasetSplit,
    target: Product,
    products: list[Product],
    rng: random.Random,
) -> MatchingEvaluationCase:

    candidates = build_candidate_catalog(
        target,
        products,
        rng,
    )

    candidate_names = {
        normalize_description(product.product_name)
        for product in candidates
    }

    descriptions = [
        description
        for description in UNRELATED_DESCRIPTIONS
        if (
            normalize_description(description)
            not in candidate_names
        )
    ]

    if not descriptions:

        raise ValueError(
            "No unrelated descriptions available."
        )

    description = rng.choice(descriptions)

    return MatchingEvaluationCase(
        case_id=case_id,
        category=EvaluationCategory.UNRELATED_PRODUCT,
        split=split,
        query_description=description,
        query_product_id=None,
        unit_of_measure=target.unit_of_measure,
        candidate_products=candidates,
        ground_truth_product_id=None,
        expected_product_id=None,
        expected_status=MatchStatus.UNMATCHED,
        notes="Query describes a product outside the candidate catalog.",
    )

def generate_case(
    case_id: str,
    category: EvaluationCategory,
    split: DatasetSplit,
    target: Product,
    products: list[Product],
    rng: random.Random,
) -> MatchingEvaluationCase | None:

    if category in POSITIVE_CATEGORIES:

        return create_positive_case(
            case_id,
            category,
            split,
            target,
            products,
            rng,
        )

    generators = {
        EvaluationCategory.NUMERIC_CONFLICT:
            create_numeric_conflict_case,

        EvaluationCategory.AMBIGUOUS_DESCRIPTION:
            create_ambiguous_case,

        EvaluationCategory.UNAUTHORIZED_PRODUCT_ID:
            create_unauthorized_case,

        EvaluationCategory.UNRELATED_PRODUCT:
            create_unrelated_case,
    }

    generator = generators[category]

    return generator(
        case_id,
        split,
        target,
        products,
        rng,
    )


def case_signature(
    case: MatchingEvaluationCase,
) -> tuple:

    candidates = tuple(
        sorted(
            (
                product.product_id,
                product.product_name,
                product.unit_of_measure,
            )
            for product in case.candidate_products
        )
    )

    return (
        case.category.value,
        case.query_description,
        case.query_product_id,
        case.unit_of_measure,
        candidates,
    )


def generate_split(
    products: list[Product],
    split: DatasetSplit,
    cases_per_category: int,
    rng: random.Random,
) -> list[MatchingEvaluationCase]:

    cases = []

    seen_signatures = set()

    for category in EvaluationCategory:

        generated = 0

        attempts = 0

        max_attempts = cases_per_category * 200

        while generated < cases_per_category:

            attempts += 1

            if attempts > max_attempts:

                raise RuntimeError(
                    f"Unable to generate enough cases "
                    f"for {category.value} "
                    f"in {split.value}."
                )

            target = rng.choice(products)

            case_id = (
                f"{split.value}-"
                f"{category.value}-"
                f"{generated + 1:03d}"
            )

            case = generate_case(
                case_id,
                category,
                split,
                target,
                products,
                rng,
            )

            if case is None:
                continue

            signature = case_signature(case)

            if signature in seen_signatures:
                continue

            seen_signatures.add(signature)

            cases.append(case)

            generated += 1

        print(
            f"{split.value:<12} "
            f"{category.value:<28} "
            f"{generated:>3}"
        )

    rng.shuffle(cases)

    return cases

def validate_dataset(
    calibration_cases: list[MatchingEvaluationCase],
    test_cases: list[MatchingEvaluationCase],
) -> None:

    all_cases = calibration_cases + test_cases

    case_ids = [
        case.case_id
        for case in all_cases
    ]

    if len(case_ids) != len(set(case_ids)):

        raise ValueError(
            "Duplicate evaluation case IDs."
        )

    calibration_ids = {
        product.product_id
        for case in calibration_cases
        for product in case.candidate_products
    }

    calibration_ids.update(
        case.ground_truth_product_id
        for case in calibration_cases
        if case.ground_truth_product_id is not None
    )

    test_ids = {
        product.product_id
        for case in test_cases
        for product in case.candidate_products
    }

    test_ids.update(
        case.ground_truth_product_id
        for case in test_cases
        if case.ground_truth_product_id is not None
    )

    overlap = calibration_ids & test_ids

    if overlap:

        raise ValueError(
            f"Product leakage detected: {overlap}"
        )

    for cases, expected_count, expected_split in [
        (
            calibration_cases,
            CALIBRATION_CASES_PER_CATEGORY,
            DatasetSplit.CALIBRATION,
        ),
        (
            test_cases,
            TEST_CASES_PER_CATEGORY,
            DatasetSplit.TEST,
        ),
    ]:

        counts = Counter(
            case.category
            for case in cases
        )

        for category in EvaluationCategory:

            if counts[category] != expected_count:

                raise ValueError(
                    f"Incorrect case count: "
                    f"{category.value}"
                )

        for case in cases:

            if case.split != expected_split:

                raise ValueError(
                    "Incorrect dataset split."
                )

            candidate_ids = {
                product.product_id
                for product in case.candidate_products
            }

            if (
                case.category
                == EvaluationCategory.UNAUTHORIZED_PRODUCT_ID
                and case.query_product_id in candidate_ids
            ):

                raise ValueError(
                    "Unauthorized product exists in catalog."
                )

    print("\nDataset validation passed.")

    print("Product ID leakage: 0")

def save_cases(
    path: Path,
    cases: list[MatchingEvaluationCase],
) -> None:

    records = [
        case.model_dump(mode="json")
        for case in cases
    ]

    with path.open(
        "w",
        encoding="utf-8",
    ) as file:

        json.dump(
            records,
            file,
            indent=4,
            ensure_ascii=False,
        )


def main() -> None:

    rng = random.Random(RANDOM_SEED)

    products = load_products()

    calibration_products, test_products = split_products(
        products,
        rng,
    )

    print("RECONFLOW MATCHING DATASET GENERATION")

    print("=" * 65)

    print("Total source products:", len(products))

    print(
        "Calibration products:",
        len(calibration_products),
    )

    print(
        "Test products:",
        len(test_products),
    )

    print("\nGENERATING CASES")

    print("=" * 65)

    calibration_cases = generate_split(
        calibration_products,
        DatasetSplit.CALIBRATION,
        CALIBRATION_CASES_PER_CATEGORY,
        rng,
    )

    test_cases = generate_split(
        test_products,
        DatasetSplit.TEST,
        TEST_CASES_PER_CATEGORY,
        rng,
    )

    validate_dataset(
        calibration_cases,
        test_cases,
    )

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    save_cases(
        OUTPUT_DIR / "calibration.json",
        calibration_cases,
    )

    save_cases(
        OUTPUT_DIR / "test.json",
        test_cases,
    )

    all_cases = calibration_cases + test_cases

    status_counts = Counter(
        case.expected_status.value
        for case in all_cases
    )

    metadata = {
        "random_seed": RANDOM_SEED,
        "source_products": len(products),
        "calibration_product_ids": sorted(
            product.product_id
            for product in calibration_products
        ),
        "test_product_ids": sorted(
            product.product_id
            for product in test_products
        ),
        "calibration_cases": len(calibration_cases),
        "test_cases": len(test_cases),
        "total_cases": len(all_cases),
        "category_distribution": dict(
            Counter(
                case.category.value
                for case in all_cases
            )
        ),
        "expected_status_distribution": dict(
            status_counts
        ),
        "target_catalog_size": CATALOG_SIZE,
        "product_id_leakage": 0,
    }

    with (
        OUTPUT_DIR / "metadata.json"
    ).open(
        "w",
        encoding="utf-8",
    ) as file:

        json.dump(
            metadata,
            file,
            indent=4,
        )

    print("\nDATASET SUMMARY")

    print("=" * 65)

    print(
        "Calibration cases:",
        len(calibration_cases),
    )

    print(
        "Test cases:",
        len(test_cases),
    )

    print("Total cases:", len(all_cases))

    print("\nExpected status distribution:")

    for status, count in sorted(
        status_counts.items()
    ):

        print(f"{status}: {count}")

    print("\nDataset saved to:", OUTPUT_DIR)


if __name__ == "__main__":

    main()