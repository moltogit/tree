# UX-RULES — Directiva UX-First (P0)

> Este archivo es **obligatorio** en el contexto de todo sub-agente Frontend y QA antes de
> escribir código. Una entrega que viole cualquiera de estas reglas se considera fallida,
> aunque sus tests pasen. La verificación es por gestos reales en Playwright.

## 1. Principios innegociables

1. **Cero formularios complejos.** No existe ningún modal con múltiples campos para crear o
   conectar personas. Crear una persona = un gesto + escribir el nombre *inline* sobre la
   tarjeta. Todos los demás atributos son opcionales.
2. **Zero-config.** El primer ingreso cae directo en el canvas con una tarjeta enfocada
   (`Empezá acá — escribí un nombre`). Sin asistentes, sin pantallas de setup. Las políticas
   seguras (ocultar datos de personas vivas al compartir) están activas por defecto.
3. **Manipulación directa.**
   - Arrastrar desde un conector al vacío crea el familiar según la dirección:
     arriba = padre/madre, costado = pareja, abajo = hijo/a. La tarjeta se posiciona donde se
     soltó y el cursor queda en el nombre.
   - Arrastrar de persona a persona une nodos existentes. Feedback verde = válido,
     rojo + tooltip = ciclo ancestral u operación inválida.
   - Soltar `.ged` sobre el canvas importa; soltar imagen/PDF sobre una tarjeta adjunta.
4. **1–2 clics.** Seleccionar una tarjeta muestra una barra flotante con
   `+ Padre/Madre`, `+ Pareja`, `+ Hijo/a`, `Detalles`, `Eliminar`. Clic en una conexión
   muestra `Desvincular` (corta la relación sin borrar personas).
5. **Optimistic UI + Deshacer.** Eliminar/desvincular se aplica al instante, sin confirmación
   bloqueante. Aparece un toast con `Deshacer` y funcionan `Ctrl/Cmd+Z` y
   `Ctrl/Cmd+Shift+Z`, respaldados por operaciones reversibles del backend.
6. **Revelación progresiva + autosave.** El inspector lateral está cerrado por defecto y se
   abre con doble clic o el botón `Detalles`. **No hay botón Guardar**: cada campo persiste
   con debounce de 400 ms y muestra un indicador sutil (`Guardado`).

## 2. Presupuesto de interacción (verificado en E2E)

| Acción | Interacción | Atajo | Máx. pasos |
| --- | --- | --- | --- |
| Crear familiar conectado | drag desde handle al vacío, o `+` flotante + nombre | `Tab` pareja · `Enter` hijo/a · `Shift+Enter` padre/madre | 1 gesto + texto |
| Unir dos personas | drag conector A → B | — | 1 drag |
| Desvincular | clic arista → `Desvincular` | arista seleccionada + `Delete` | 2 clics |
| Eliminar persona | papelera de barra flotante | nodo seleccionado + `Delete`/`Backspace` | 1 clic / 1 tecla |
| Deshacer / Rehacer | toast o barra superior | `Ctrl/Cmd+Z` · `Ctrl/Cmd+Shift+Z` | 1 |
| Editar nombre | clic en el texto (inline) | `F2` | 1 |
| Buscar y centrar | buscador flotante | `Ctrl/Cmd+K` | 1 + texto |
| Ajustar vista | botón de encuadre | `F` | 1 |
| Compartir | botón `Compartir` (copia link seguro) | — | 1 clic |
| Ver parentesco | `Shift+Clic` A y B | `Shift+Clic` | 2 clics |

## 3. Reglas técnicas de implementación

- Canvas `@xyflow/react` con `panOnDrag`, zoom fluido, minimapa opcional y encuadre suave.
- Estado de UI en `zustand`; historial Undo/Redo como pila de comandos con `undo_token`
  del backend cuando la operación lo requiera.
- Datos remotos con `@tanstack/react-query` y mutaciones optimistas + rollback en error.
- Notificaciones no bloqueantes con `sonner`. Paleta de comandos con `cmdk`.
- Todo control interactivo debe tener `aria-label` y ser alcanzable por teclado.
- Ningún flujo crítico puede depender de hover (debe funcionar con teclado y touch).
- Errores del backend se muestran como toast accionable, nunca como alert().
- El nombre de una tarjeta se edita con un `<input>`/`contentEditable` sin abrir drawer.
- El canvas debe mantener ≥ 55 fps con 500 nodos visibles (medido en la ola 4).

## 4. Criterios de rechazo automáticos

- Aparece un modal de creación/edición con más de un campo.
- Existe un botón "Guardar" para el autosave.
- Eliminar pide confirmación bloqueante en vez de ofrecer Deshacer.
- Crear un familiar requiere más de un gesto + tipear el nombre.
- El inspector está abierto por defecto en el primer render.
- Un atajo listado en la tabla no funciona con foco en el canvas.
