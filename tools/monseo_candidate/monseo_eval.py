"""Evaluación local con etiquetas editoriales fijas, sin entrenamiento."""
from pathlib import Path
from collections import Counter
from monseo_research import audit


def evaluate(filename="monseo_intent.tsv"):
    matrix = Counter()
    errors = []
    seen = set()
    for line in Path(__file__).with_name(filename).read_text("utf8").splitlines():
        expected, *queries = line.split("\t")
        for query in queries:
            if not query or query in seen:
                raise ValueError(query)
            seen.add(query)
            actual = audit("02-03", query)["intent"]
            matrix[expected, actual] += 1
            if actual != expected:
                errors.append((query, expected, actual))
    for label in sorted({key[0] for key in matrix}):
        tp = matrix[label,label]
        predicted = sum(n for (_,y),n in matrix.items() if y==label)
        support = sum(n for (x,_),n in matrix.items() if x==label)
        print(label, "precision", tp/max(1,predicted), "recall", tp/support, "n", support)
    print("errores", errors)
    print("exactitud", 1-len(errors)/len(seen), "n", len(seen))
    return matrix


if __name__ == "__main__":
    evaluate()
    evaluate("monseo_holdout.tsv")
