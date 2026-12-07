# TNT SUPER CLAN · Traductor de Discord

Cada persona selecciona su idioma en `#general`. El bot le asigna un rol y abre su canal de idioma. Cuando escribe allí, su mensaje aparece traducido en los otros siete canales, mostrando únicamente su nombre/avatar y el texto traducido. Discord añade el encabezado del bot. No se usan cuentas personales ni webhooks para suplantar al autor.

Los administradores ven todos los canales: Discord ignora las restricciones de canal para el permiso Administrador. El resto de miembros conserva `#general`, un canal de idioma y cualquier canal de voz/medios que el servidor ya permita. El bot no cambia voz ni `clips-and-highlights`.

## Canales del servidor

Servidor: `1576672775475560698`. Selector en `general`: `1576672776159494195`.

| Idioma | Canal | ID |
|---|---|---|
| Español | español | 1579614696221315153 |
| English | english | 1579614709320130631 |
| Polski | polski | 1579614820389359788 |
| Deutsch | deutsch | 1579615001000550400 |
| Français | français | 1579615048723206195 |
| Nederlands | nederlands | 1579615128746328225 |
| Türkçe | türkçe | 1579615442962616420 |
| Lietuvių | lietuvių-kalba | 1579616441219682335 |

## Costo cero y límites reales

El proveedor predeterminado es **MyMemory**, una API con cuota gratuita. No requiere tarjeta ni clave. Su cuota anónima suele ser **5.000 caracteres/día por IP**: un mensaje de 100 caracteres enviado a siete idiomas puede consumir unos 700 caracteres. En Render se puede compartir IP con otros servicios. La caché evita gastar de nuevo por el mismo texto/par de idiomas durante seis horas.

No es traducción gratuita ilimitada. Al agotarse la cuota, se avisa en `#general` (máximo un aviso cada 15 minutos) y se pausa el proveedor por una hora. No hay compra, suscripción, cambio automático de proveedor ni reenvío posterior de mensajes fallidos. Los mensajes originales permanecen en su canal. `/estado` muestra fallos y cola.

Opcionalmente `MYMEMORY_EMAIL` permite enviar **tu propio email** al proveedor para solicitar una cuota mayor según sus condiciones. No es necesario para iniciar. El código nunca utiliza identidades inventadas ni modifica IP para evadir límites.

También admite una **instancia propia de LibreTranslate** con `TRANSLATOR=libretranslate`, `LIBRETRANSLATE_URL=https://tu-instancia` y, si corresponde, `LIBRETRANSLATE_API_KEY`. No se proporciona ni presupone una instancia pública ilimitada. Ejecutar sus modelos en Render Free requiere una prueba de memoria aparte; este proyecto no los instala.

- [Especificaciones de MyMemory](https://mymemory.translated.net/doc/spec.php)
- [Cuotas de MyMemory](https://mymemory.translated.net/doc/usagelimits.php)
- [LibreTranslate propio](https://docs.libretranslate.com/guides/faq/)

## Crear e instalar el bot en Discord

1. Crea una aplicación independiente en [Discord Developer Portal](https://discord.com/developers/applications), por ejemplo **TNT Translator**. No reutilices Pokebot si ya tiene otra función.
2. En **Bot**, activa **Message Content Intent**. No hacen falta Presence Intent ni Server Members Intent.
3. Genera el token y guárdalo **solo como `DISCORD_TOKEN` en los secretos de Render**. No lo pegues en Discord, GitHub ni el chat.
4. En **Installation** u **OAuth2 → URL Generator**, selecciona instalación en servidor, scopes `bot` y `applications.commands`.
5. Permisos del bot: **View Channels**, **Send Messages**, **Read Message History**, **Embed Links**, **Manage Roles**, **Manage Channels**. No necesita Administrador ni Gestionar mensajes.
6. Invítalo únicamente a **TNT SUPER CLAN**. En la lista de roles del servidor, coloca el rol del bot por encima de los roles `TNT · Idioma`.

## Desplegar en Render Free

El repositorio contiene `render.yaml` para un **Web Service gratuito**, sin workers de pago ni base de datos de pago.

1. En Render, crea un **Blueprint** desde este repositorio y revisa que el único servicio use el plan **Free**. También puedes crear Web Service manualmente.
2. Configura `DISCORD_TOKEN` como variable secreta. El ID del servidor y el resto de valores ya están en el Blueprint.
3. Build: `pip install -r requirements.txt`. Start: `python -m tntbot`. Python 3.12.
4. Espera a que `/health` responda y que el bot aparezca conectado en Discord.
5. En Discord ejecuta **`/configurar`** como administrador. Revisa el resumen y confirma: crea ocho roles sin permisos globales, restringe los ocho canales de idiomas y publica el selector en `#general`.
6. **Descarga el archivo de permisos anteriores** entregado por el comando. Permite restituir manualmente los permisos si es necesario. No se ofrece restauración automática desde archivo.
7. Comprueba `/ready`: responde 200 cuando Discord está conectado y los permisos configurados; antes responde 503.

La configuración se detiene si detecta roles duplicados, roles de idioma con permisos globales, jerarquía incorrecta o permisos explícitos de acceso para otros roles/miembros en los canales. No elimina esas excepciones a escondidas. Si falla al modificar canales, intenta restaurar los permisos previos e informa cualquier restauración fallida. Pueden quedar roles vacíos creados durante un intento fallido.

### Monitor periódico configurado

`.github/workflows/monitor.yml` hace un **GET** a `https://tntsuperclan.onrender.com/health` cada **5 minutos**, desde GitHub Actions. No requiere token ni datos privados y funciona con el computador apagado. También se puede iniciar desde Actions → Monitor Render bot → Run workflow. Los runners estándar son gratuitos para este repositorio público; el job se omite si el repositorio se vuelve privado. Los Cron Jobs de Render tienen cobro mínimo y no forman parte de esta configuración.

GitHub puede retrasar u omitir ejecuciones programadas con alta carga. En repositorios públicos deshabilita los workflows programados después de 60 días sin actividad en el repositorio: revisa y vuelve a habilitar el monitor cuando corresponda. El cron no garantiza disponibilidad permanente. No se generan commits artificiales para eludir esa política.

El monitor evita normalmente la inactividad de 15 minutos, pero no elimina las cuotas ni los reinicios de Render. Las 750 horas gratuitas mensuales se comparten entre los servicios del workspace. Un único servicio funcionando 31 días consume 744 horas. Sin garantía de disponibilidad continua.

- [Render Free](https://render.com/docs/free)
- [Cron Jobs de Render](https://render.com/docs/cronjobs)
- [Ejecuciones programadas de GitHub](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)
- [Costos de GitHub Actions](https://docs.github.com/en/billing/concepts/product-billing/github-actions)

## Uso

- **Selector en general:** elige o cambia idioma. El cambio solo gestiona roles de idioma TNT; conserva los otros roles del miembro.
- **Escribe en tu canal:** se traduce a los otros siete canales. `#general` se reserva para el selector y avisos, y no se traduce.
- **`/estado`:** consulta estado, proveedor, cola y fallos. Respuesta privada.
- **`/configurar`:** configuración inicial, solo administrador y con confirmación.
- **`/panel`:** recupera el selector, solo administrador. Busca un panel previo entre los últimos 100 mensajes para evitar duplicados.
- **`/respaldo`:** descarga el respaldo local mientras exista, solo administrador.

## Privacidad y alcance

Solo se procesan mensajes nuevos de personas en los ocho canales configurados. Se ignoran otros servidores, DMs, mensajes de bots y webhooks. No se recorre ni traduce el historial anterior. El texto se envía a MyMemory o a la instancia de LibreTranslate configurada; el panel lo informa a los usuarios. MyMemory recibe el texto en su API de consulta; no se llama al endpoint de contribución `set`. No envíes datos confidenciales por canales traducidos si no deben llegar al proveedor.

Se guarda una caché local de traducciones, sin texto original en claro, con caducidad de seis horas, además de IDs que relacionan originales y copias. Los logs no incluyen texto de mensajes ni tokens. Las menciones de los mensajes copiados no generan notificaciones.

La detección de idioma es aproximada. Para mensajes de menos de 20 letras o detección insegura, se usa el idioma del canal. La traducción procesa como máximo los primeros 4.000 caracteres del mensaje. Las copias nuevas muestran únicamente nombre/avatar y traducción, sin texto original, enlaces ni pie de idioma. No se traducen imágenes, audio, voz ni archivos, ni se retransmiten adjuntos en esta versión. Los mensajes publicados antes del cambio de formato conservan su aspecto anterior.

Ediciones y borrados se propagan mientras existan las relaciones locales. **Render Free borra el disco al reiniciar/desplegar**: los roles, permisos y selección de idioma sobreviven en Discord, pero se pierden caché, respaldo local y seguimiento de copias antiguas. Después de un reinicio, editar un mensaje antiguo puede generar nuevas copias y borrar un original antiguo no garantiza eliminar sus traducciones. Conserva el respaldo descargado. No se reproducen los mensajes enviados mientras el bot estuvo desconectado ni se reintentan traducciones fallidas automáticamente.

La cola admite 100 mensajes y procesa en orden. Si se llena, avisa; no debe utilizarse como registro garantizado de todas las conversaciones. Para un servidor activo, este prototipo necesita un proveedor con cuota suficiente y almacenamiento persistente.

## Desarrollo y pruebas

```sh
python -m venv .venv
# Activa el entorno virtual según tu sistema
pip install -r requirements-dev.txt
python -m pytest -q
```

Para ejecutar localmente, copia `.env.example` a `.env`, configura el token y ejecuta `python -m tntbot`. Para probar solo HTTP sin Discord: `DRY_RUN=true` en `.env`; `/health` responde y `/ready` permanece 503. **DRY_RUN no traduce ni conecta el bot.**

## Verificación después del despliegue

1. `/health`: 200; `discord_connected: true`; `bridge_configured: true`.
2. `/ready`: 200.
3. Con una cuenta **sin Administrador**, elegir Español: general y español visibles, otros idiomas ocultos.
4. Cambiar a English: español oculto y english visible, otros roles del usuario conservados.
5. Escribir una frase en español y verificar las siete copias con nombre/avatar y texto traducido, sin campos adicionales. El bot no debe generar bucles.
6. Editar/borrar la frase antes de un reinicio: las copias deben actualizarse/borrarse.
7. Probar un fallo del proveedor: aviso limitado en general, sin publicar errores del proveedor como traducciones.

El archivo de configuración y las pruebas automatizadas no sustituyen esta verificación real con Discord y Render.
