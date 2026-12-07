# Inicio local de MOTIQ en Windows

Usa una terminal de PowerShell para iniciar Controller, Bridge, robot-chooser y Expo. El Bridge emite los
tokens de Grok Voice con la clave configurada en Settings. El arranque mantiene el control en simulación.

## 1. Iniciar MOTIQ

Cierra las terminales antiguas de Controller/Bridge/Expo para liberar los puertos. RoboDK puede permanecer abierto.
Abre PowerShell y ejecuta estos comandos:

```powershell
cd C:\Users\josea\GROK_HACK\MOTIQ
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\bridge\start_robodk.ps1
```

En **http://localhost:8081**, abre **Robots → RoboDK scene**. Si RoboDK está cerrado, pulsa **Open RoboDK**.
Si ya está abierto y el controlador perdió la conexión, pulsa **Reconnect RoboDK**. Selecciona una estación y
pulsa **Connect** junto al robot que quieras controlar. **Close RoboDK → Confirm close** solicita el cierre normal
de la ventana. Si RoboDK pregunta si quieres guardar, responde en su ventana. MOTIQ sigue abierto y puedes volver
a iniciar RoboDK desde la app. Al abrirlo de nuevo se carga la estación configurada para el arranque.

También puedes usar **Terminal → Run Task → MOTIQ: RoboDK local stack** en VS Code.

| Servicio | Puerto | Función |
| --- | --- | --- |
| robot-chooser | 8771 | Robot seleccionado y configuración READY |
| RoboDK | 20500 | API de simulación |
| Robot Controller | 8765 | Validación y ejecución en robodk_sim |
| MOTIQ Bridge | 8080 | Herramientas de la app y tokens de Grok Voice |
| Expo web | 8081 | App local |

El launcher conserva el robot seleccionado y exige `READY` con backend `robodk_sim`. Comprueba cada servicio
antes del siguiente y configura una clave efímera compartida entre Bridge y Expo sin escribirla en archivos.
Mantén abierta esta terminal. Ctrl+C cierra sus servicios y deja RoboDK abierto.
Los logs de simulación van a una carpeta temporal `motiq-stack-*` indicada en la terminal.

Si quedan servicios en segundo plano después de cerrar PowerShell, añade `-Restart` al comando de inicio.
El lanzador comprueba que los procesos pertenecen a esta copia de MOTIQ y que el controlador no tiene una tarea activa.
Puedes combinar `-Restart` con `-PrepareSimulationScene` para corregir contactos de reposo al conectar a la estación de demo.

## 2. Configurar Grok Voice

En **Settings → Connections**, introduce tu **xAI API key** y pulsa **Save key**. El Bridge valida la clave con
xAI y la cifra para tu usuario de Windows en `bridge/.secrets/`, excluida de Git. La clave queda disponible al
volver a abrir MOTIQ. Las nuevas sesiones de Talk reciben un token temporal. Para retirar la clave, pulsa
**Delete saved key**.

La gestión de la clave funciona desde el navegador del mismo PC. Un servidor de tokens externo sigue disponible
como alternativa si inicias el launcher con `-TokenUrl`.

## 3. Comprobar sin mover robots

1. Espera `[OK]` y abre **http://localhost:8081**, no una versión antigua desplegada en HTTPS.
2. Recarga tras reiniciar Expo y permite el micrófono.
3. En Robots, pulsa **Open RoboDK** si hace falta y confirma el modelo conectado.
4. Guarda la clave desde Settings y abre Talk. Escribe o di «Hola» para comprobar la respuesta.

Diagnóstico sin iniciar servicios, pedir tokens ni mover robots:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\bridge\start_robodk.ps1 -CheckOnly
```

El launcher es para navegador en el mismo PC. Un móvil necesita URLs LAN y otra configuración.

## Rechazos del workspace y recuperación

Para destinos en toda la mesa, empujes con distancia/dirección y paths por puntos o círculos, consulta
[Table contact and paths](../robot_controller/docs/TABLE_CONTACT_PATHS.md). La política explícita
`collision_policy: table_and_tagged` conserva colisiones con mesa, objetos protegidos, geometría desconocida
y otros robots; permite contacto con objetos manipulables registrados sin tag. Requiere aplicar robot-chooser,
reiniciar MOTIQ y abrir una sesión Voice nueva. No desactives globalmente las colisiones en RoboDK.

En modo `box`, el workspace es una caja operacional configurada por robot-chooser, no todo el alcance cinemático del robot.
La app muestra los límites que el controlador tiene **en memoria**, en metros y marco base. Por ejemplo, el
catálogo demo xArm5 usa Y entre -0.29 y +0.29 m: desde Y=0, pedir 30 cm a la izquierda apunta a Y=0.30 y se
rechaza, aunque la distancia sea potencialmente alcanzable. El rechazo no significa que el robot se haya movido.
IK y colisiones también deben aprobarse aunque el destino esté dentro de la caja.

En modo `kinematic` ya no se aplican esa caja lateral ni el techo Z: RoboDK decide el alcance real mediante IK,
límites articulares y la comprobación completa de colisiones. Se conserva el mínimo Z del TCP (15 mm en la demo).
El modo se guarda con `robot_chooser set workspace_mode kinematic`; requiere reiniciar MOTIQ y una sesión de voz
nueva. Pedir 50 cm no se rechaza por la proyección de la mesa, pero puede rechazarse si el camino real es inviable.

Si aparece FAULT o CANCELLED, en **Robots → Arm → Reset simulation fault** puedes solicitar recuperación explícita.
También puedes decir **"Reset simulation fault"** o **"Reinicia el fallo de simulación"**. Voice propondrá un plan
de solo reset y pedirá confirmación. Tras tu sí, llama `arm_reset_simulation_fault` y comunica el resultado real.
No debes repetir el movimiento fallido como parte del reset; cualquier movimiento posterior requiere otra petición
y aprobación. Los resets no se guardan como skills de movimiento.
Solo se admite `robodk_sim`, sin tareas activas ni robot ocupado, con feedback fresco, modo/frame/TCP válidos y
posición/articulaciones dentro de límites. No mueve, no modifica el workspace, no reintenta el comando y no borra
su registro histórico. Una configuración o posición todavía inválida mantiene el rechazo.

Tras seleccionar otro robot, reinicia **solo la terminal MOTIQ** (Ctrl+C y el comando de inicio). La terminal de
tokens puede permanecer abierta. La selección en disco no cambia el modelo de un controlador que sigue ejecutándose.
No amplíes los límites solo para evitar una negativa: configura el workspace por robot en robot-chooser y verifica
la celda de simulación. El catálogo usa `default_workspace`; los cambios de celda usan `workspace_overrides` en
`robot-chooser/hardware.yaml` y requieren aplicar la configuración y reiniciar el controlador.

Si falta la estación, con RoboDK abierto y sin controlador activo:

```powershell
cd robot_controller
.venv\Scripts\python.exe -m robot_control.cli setup-station
```

Este comando crea una celda demo. No reemplaces una estación personalizada sin guardar sus cambios.
No conecta hardware ni ejecuta movimientos; verifica la geometría antes de cualquier futura prueba de movimiento.
# Repair a legacy simulation station before starting

If an old station has disabled object/table pairs or objects exactly touching the table, stop the MOTIQ stack
terminal (not the token-server terminal), open RoboDK, and run from the repository root:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\bridge\start_robodk.ps1 -PrepareSimulationScene
```

This explicit option performs station-only setup before the controller starts: restores required table protection
and adjusts unheld upright objects at surface contact to 1 mm clearance. No robot movements or automatic task
retries run. Attached objects, deep penetration, invalid footprints and remaining collisions refuse setup; do not
disable table checking to bypass them. Station edits are not automatically saved. Every normal controller startup
also reapplies/verifies the required object/table pairs, so opening an older saved map cannot silently disable them.
See [pickup/placement recovery](../robot_controller/docs/PICK_PLACE_RECOVERY.md) for constraints and voice checks.
