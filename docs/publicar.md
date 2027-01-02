# Publicar la demo

La demo es un sitio estático: el reproductor y los guiones del catálogo. Se arma en la PC y se sirve en arya, en `/linea`.

## Armarlo

```
sim/.venv/Scripts/python scripts/publicar.py
```

Deja el sitio en `salidas/publicar/linea` y el paquete en `salidas/publicar/linea.tar.gz` (unos 14 MB, más de la mitad del video). No arma nada si falta un guion del catálogo o si un universo cambió después de calcularlo.

- Van solo los guiones del catálogo, no todo `salidas/guiones/`.
- El video del README (`docs/media/linea.mp4`) va incluido y queda en `/linea/linea.mp4`: GitHub no lo reproduce, solo deja bajarlo.
- `version.txt` lleva el commit del que salió. Si había cambios sin commit, termina en `-modificado` y no se deja subir.

## Probarlo

```
sim/.venv/Scripts/python scripts/publicar.py --probar
```

Lo sirve en `http://localhost:8090/linea/`, en la misma ruta y con la misma política de seguridad (CSP) que arya. Lo que la política bloquea se ve en la consola del navegador.

## Subirlo

1. `sim/.venv/Scripts/python scripts/publicar.py --subir` copia el paquete a arya por SSH y muestra su sha256.
2. En arya, `publicar-linea.sh` (del repo `arya-web`) comprueba el sha256 y cambia la versión publicada. Pide la clave de administración, así que lo corre una persona. El comando exacto y cómo volver a la versión anterior están en el README de `arya-web`.

La primera vez, además, hay que desplegar `arya-web` con la ruta `/linea` del Caddyfile.

## El video y el GIF

Los del README (`docs/media/linea.mp4` y `linea.gif`) se graban desde los guiones, cuadro por cuadro, sin instalar nada. Conviene rehacerlos cuando cambia la línea:

1. Levantar el reproductor: `npm --prefix web run dev`.
2. Abrir `http://localhost:5173/grabar.html` en Chrome.
3. En la consola del navegador: `await grabar.video()` y `await grabar.gif()`. Tardan menos de medio minuto y quedan en `docs/media/`.

El video lleva los textos en inglés; con `grabar.html?lang=es` salen en español. El GIF no lleva textos.

Las tomas (momento, cámara y texto) están en `web/src/grabar/tomas.ts`. La página no forma parte de la demo publicada.
