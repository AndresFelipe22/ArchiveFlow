const raw = $json.stdout || $json.stderr || '{}';

let payload;

try {
  payload = JSON.parse(raw);
} catch (error) {
  payload = {
    status: 'error',
    profile_name: 'sin-perfil',
    email_subject: '[ArchiveFlow] Error al parsear la salida',
    email_html: `<p>No se pudo interpretar la salida del comando.</p><pre>${raw}</pre>`,
    email_text: raw,
  };
}

return [
  {
    json: {
      payload,
      subject: payload.email_subject || '[ArchiveFlow] Resultado del proceso',
      html: payload.email_html || `<pre>${JSON.stringify(payload, null, 2)}</pre>`,
      text: payload.email_text || JSON.stringify(payload, null, 2),
      status: payload.status || 'error',
    },
  },
];
