# Tests de carga y rendimiento (W4-M4)

Estos tests corren siempre en `pytest` (no tienen skip) contra PostgreSQL real.
El orden de resolución de base es el mismo que la suite de integración:

1. `TREE_TEST_DATABASE_URL`
2. `TREE_DATABASE_URL`
3. Testcontainers (`pgvector/pgvector:pg16`)

## Cómo correrlos

```bash
cd backend
TREE_TEST_DATABASE_URL='postgresql://user:pass@host:5432/db' uv run pytest -s tests/load
```

Si ya corrés la suite completa:

```bash
TREE_TEST_DATABASE_URL='postgresql://user:pass@host:5432/db' uv run pytest -q
```

## Dataset

El fixture `load_dataset` siembra una base limpia por test con:

- 1 árbol.
- 5.000 personas activas.
- 2.500 uniones (parejas enlazadas en cadena: cada unión conecta a la
  siguiente a través de un hijo/pareja).
- 7.498 links derivados (2.500 partner + 4.998 parent-child).
- Limpieza con `TRUNCATE ... RESTART IDENTITY CASCADE` antes y después de cada
  test.

La carga usa `INSERT` masivo por SQLAlchemy/asyncpg y tarda ~0,5 s en un
Postgres local.

## Pruebas y umbrales

1. `test_full_subgraph_5000_nodes_p95_under_200ms`
   - Mide el roundtrip HTTP ASGI real de
     `GET /api/v1/trees/{tree_id}/subgraph` (app FastAPI + middleware + DB +
     serialización JSON), con 3 warm-ups y 25 mediciones.
   - Verifica 5.000 personas, 2.500 uniones y 7.498 links en la primera
     respuesta.
   - Assert: `p95 < 0.200` (200 ms).
   - Para árboles completos con recursos de DB, el endpoint usa
     `SubgraphReader`: una única consulta PostgreSQL que arma el JSON exacto
     del contrato (mismo orden, filtros y formato que `TreeService`), evitando
     materializar ~15k objetos de dominio, el GC cíclico y el costo de
     serialización en Python. El camino con `root_person_id` sigue usando
     `TreeService` con SQL directo y el serializer `orjson`.
   - `TreeService.get_subgraph` y los repositorios también se optimizaron
     (SELECTs directos, sin sets por unión, links sin orden intermedio).

2. `test_ten_concurrent_subgraph_requests_are_stable`
   - Dispara 10 requests concurrentes al mismo endpoint con
     `asyncio.gather`.
   - Verifica 10 respuestas `200` con cuerpo completo y tiempo total
     `< 2.0 s`.

3. `test_kinship_chain_of_5000_persons_under_200ms`
   - Benchmark de dominio puro: cadena de 5.000 personas y 4.999 links
     `parent_child`, `calculate_kinship` de extremo a extremo.
   - Verifica `degree == 4999` y `p95 < 0.200` (200 ms).

## Resultados esperados

Medición local (PostgreSQL 16 en socket Unix, Python 3.12, 25 muestras):

| Prueba | p50 | p95 | max / total | Umbral |
|---|---|---|---|---|
| Subgraph full 5.000 nodos (HTTP ASGI) | ~100–120 ms | ~103–126 ms | ~104–128 ms | p95 < 200 ms |
| 10 requests concurrentes | — | — | ~0,28–0,32 s | < 2,0 s |
| Kinship cadena 5.000 personas | ~84 ms | ~86–156 ms | ~153 ms | p95 < 200 ms |

Medido con la instrumentación de cobertura activa (el addopts de pytest), que
es como corre en CI; en ejecuciones aisladas los valores son similares o algo
más rápidos. En la suite completa el p95 puede variar unos milisegundos por
carga de CPU del runner.

El primer request de warm-up puede verse más lento (~200 ms) por apertura de
conexiones del pool; se excluye de las mediciones. En CI los valores pueden
variar según CPU; los márgenes apuntan a que el p95 quede holgadamente por
debajo de 200 ms.
