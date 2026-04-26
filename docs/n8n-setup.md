# Integracion con n8n

## Idea

El proyecto ya deja todo listo para que n8n solo haga dos cosas:

1. Ejecutar el proceso cada 15 dias.
2. Enviar el resultado por correo.

La CLI devuelve JSON con:

- estado final
- cantidad y peso de archivos eliminados
- cantidad y peso de archivos subidos
- errores y advertencias
- asunto y cuerpo HTML sugeridos para el correo

## Requisitos previos

- n8n con `Execute Command` habilitado.
- Python disponible en el host donde corre n8n.
- Este proyecto clonado en la maquina.
- SMTP configurado en n8n.

## Paso 1: habilitar `Execute Command`

En algunas instalaciones de n8n el nodo viene excluido por defecto.

Revisa `NODES_EXCLUDE`. Si contiene `n8n-nodes-base.executeCommand`, habilitalo dejando por ejemplo:

```env
NODES_EXCLUDE=[]
```

## Paso 2: crear el workflow

### Nodo 1: Schedule Trigger

Configuracion sugerida:

- Trigger Interval: `Days`
- Days Between Triggers: `15`
- Trigger at Hour: `6`
- Trigger at Minute: `0`

### Nodo 2: Execute Command

Comando sugerido:

```powershell
python "C:\Users\Felipe\Desktop\Subir y depurar n8n\run_cli.py" run --config "C:\Users\Felipe\Desktop\Subir y depurar n8n\config.local.json" --profile "curacion_mensual" --json
```

Activa la opcion equivalente a `Continue On Fail` para que el flujo igual pueda mandar correo aun si algo sale mal.

### Nodo 3: Code

Pega el contenido de [build_email_payload.js](../n8n/build_email_payload.js).

Este nodo:

- parsea el JSON del comando
- crea fallback si el proceso falla antes de responder bien
- deja listos `subject`, `html` y `text`

### Nodo 4: Send Email

Configuracion sugerida:

- Operation: `Send`
- From Email: `ArchiveFlow <notificaciones@tu-dominio.com>`
- To Email: los destinatarios reales
- Subject: `={{ $json.subject }}`
- Email Format: `HTML`
- Message / Body: `={{ $json.html }}`
- Append n8n Attribution: `off`

## Recomendacion de perfiles

Puedes tener varios perfiles y un workflow por perfil, o un solo workflow que cambie el valor de `--profile`.

Ejemplos:

- `curacion_mensual`
- `bigdata_mes_actual`
- `cliente_acme`
- `cliente_beta`

## Manejo de errores

Si el script termina con error:

- n8n igual recibe el payload de fallback del nodo `Code`
- el correo avisara que el estado fue `error`
- el detalle quedara en el JSON y HTML local

## Resultado esperado

Cada 15 dias deberias recibir un correo con:

- archivos eliminados
- peso eliminado
- archivos subidos
- peso subido
- advertencias
- errores
- ruta de los reportes generados
