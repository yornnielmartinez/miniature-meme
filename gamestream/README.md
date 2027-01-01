# GameStream Center (prototipo)

Sistema experimental para transmitir **una ventana de juego** desde Windows 7 en QEMU/GitHub Actions a un navegador o Android TV, con teclado y ratón de retorno.

## Estado

Esta es la primera base técnica, todavía no una versión de juego lista para producción:
- [x] Puente WebSocket con roles de servidor invitado y visor.
- [x] Agente Windows que captura una ventana por título usando FFmpeg `gdigrab`.
- [x] Entrada de teclado y ratón reenviada al Windows invitado.
- [x] Interfaz web inicial con detección de procesos y biblioteca configurable.
- [ ] WebRTC/H.264 de baja latencia y audio.
- [ ] APK Android TV.
- [ ] Pruebas reales con juegos DirectX y Android TV.

La primera prueba usa fotogramas JPEG por WebSocket para validar captura, conexión y controles. No se debe confundir con el transporte final de baja latencia: JPEG puede consumir bastante ancho de banda y no incluye audio.

## Componentes

- `host/bridge.py`: retransmite fotogramas del invitado a los visores y controles en sentido inverso.
- `guest/agent.py`: se ejecuta dentro de Windows 7, captura la ventana seleccionada con FFmpeg y recibe entradas.
- `web/index.html`: biblioteca, visor y teclado/ratón.
- `games.example.json`: ejemplo de juegos permitidos.

## Requisitos de prueba

1. Windows 7 SP1 x64 con Python 3.8, FFmpeg compatible con Windows 7 y acceso a red hacia el host.
2. Instalar `websockets==12.0` y `psutil==5.9.8` en el invitado.
3. En el host Linux: Python 3.10+ y `websockets==12.0`.
4. Definir el mismo secreto largo en `GAMESTREAM_TOKEN` en host e invitado.
5. Configurar el túnel y el proxy WebSocket hacia el puerto 8767.

## Arranque manual

Host:
```bash
export GAMESTREAM_TOKEN='usa-un-secreto-largo-aleatorio'
python3 host/bridge.py
```

Invitado Windows:
```bat
py -3.8 -m pip install websockets==12.0 psutil==5.9.8
py -3.8 guest\agent.py --server wss://TU_HOST/stream/guest --token TU_SECRETO --ffmpeg C:\\ffmpeg\\bin\\ffmpeg.exe --game-id ejemplo
```

El visor se sirve desde `web/index.html`. Introduce el mismo token y conecta.

## Seguridad

- No publiques el token ni lo incluyas en el repositorio.
- Usa HTTPS/WSS y un túnel privado/autenticado.
- El agente solo debe iniciar ejecutables declarados en su archivo de biblioteca.
- No abras directamente el puerto 8767 a Internet.

## Limitaciones conocidas

- `gdigrab` captura una ventana por título; algunos juegos DirectX exclusivos, protegidos o minimizados pueden producir imagen negra o no ser capturables.
- La primera versión no transmite audio.
- La ruta JPEG es para validar el flujo completo; la siguiente etapa debe sustituirla por WebRTC con H.264 y audio.
- GitHub Actions no garantiza GPU física ni una sesión persistente. El rendimiento dependerá del runner y de la aceleración disponible.
