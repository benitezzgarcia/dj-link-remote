# DJ Link Remote Bridge para Windows + iPad

Este puente permite usar el iPad para navegar por la biblioteca de rekordbox, cargar la pista seleccionada en Deck 1 o Deck 2 y ver el título, artista y BPM reales de ambos decks.

## Requisitos

- Windows 10 u 11.
- rekordbox 7 en modo **Performance**, con la biblioteca visible.
- iPad y portátil conectados a la misma red Wi-Fi.
- Para ejecutar el código fuente: Python 3.11 o posterior.

## Iniciar desde el código fuente

1. Abre PowerShell en esta carpeta.
2. Ejecuta `python -m pip install -r requirements.txt`.
3. Ejecuta `python bridge.py`.
4. Si Windows pregunta por el cortafuegos, permite el acceso únicamente en **redes privadas**.
5. Abre en Safari la dirección local que aparece en la ventana.

## Uso

- En **Playlists**, usa ▲/▼ para cambiar de lista y ◀/▶ para cerrar o abrir carpetas.
- Pulsa **Ver canciones de esta playlist** para pasar a las pistas de la lista seleccionada.
- En **Canciones**, usa ▲/▼ para recorrer las pistas visibles.
- **Cargar en Deck 1 / 2** arrastra la fila seleccionada al deck correspondiente.
- Los títulos, artistas y BPM se actualizan automáticamente en el iPad.

La interfaz pública de GitHub Pages continúa siendo una demo. El modo conectado siempre se abre desde la dirección local del portátil.
