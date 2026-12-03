# Aqualia para Home Assistant

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg?logo=homeassistantcommunitystore&logoColor=white)](https://github.com/hacs/integration)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2024.7%2B-blue?logo=homeassistant&logoColor=white)](https://www.home-assistant.io/)
[![Tests](https://img.shields.io/badge/tests-263%20passed-brightgreen?logo=pytest&logoColor=white)](tests/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Integración personalizada para Home Assistant que consulta el consumo de agua de Aqualia y crea sensores nativos, incluyendo consumo acumulado, datos de facturación y precio estimado del agua compatibles con el **Energy Dashboard**.

## Instalación con HACS (recomendado)

1. En Home Assistant ve a **HACS → Integraciones → ⋮ → Repositorios personalizados**.
2. Añade `https://github.com/eclyptox/aqualia-ha` con categoría **Integración**.
3. Busca **Aqualia** en HACS e instala.
4. Reinicia Home Assistant.
5. Ve a **Ajustes → Dispositivos y servicios → Añadir integración → Aqualia**.

## Instalación manual

1. Copia `custom_components/aqualia` dentro de la carpeta `custom_components` de tu configuración de Home Assistant.
2. Reinicia Home Assistant.
3. Ve a **Ajustes → Dispositivos y servicios → Añadir integración → Aqualia**.

## Configuración

La integración usa un flujo de dos pasos:

**Paso 1 — Credenciales**

| Campo | Descripción |
| --- | --- |
| NIF | Tu NIF sin espacios (`12345678A`) |
| Contraseña | Contraseña de tu cuenta Aqualia |

**Paso 2 — Contrato**

La integración intenta descubrir tus contratos automáticamente. Si tiene éxito, aparece un selector con todos tus contratos. Si no, introduce los códigos manualmente (ver sección siguiente).

| Campo opcional | Descripción | Por defecto |
| --- | --- | --- |
| Intervalo de consulta | Minutos entre actualizaciones | 60 |
| Días de histórico | Lecturas a recuperar en el primer arranque | 60 |

## Cambiar opciones después de instalar

En **Ajustes → Dispositivos y servicios → Aqualia → Configurar** puedes ajustar el intervalo de
consulta y los días de histórico sin borrar ni recrear la integración. Al guardar, la integración se
recarga automáticamente para aplicar el nuevo intervalo.

## Reautenticación

Si cambias la contraseña en la web de Aqualia, la integración lo detecta y Home Assistant muestra un
aviso de **"Reautenticación necesaria"**. Pulsa sobre él e introduce la nueva contraseña: los datos
del contrato se conservan y no hay que volver a configurar nada.

## Cómo obtener los códigos del contrato (solo si el discovery falla)

1. Entra en `https://oficinavirtual.aqualia.es/`.
2. Abre DevTools del navegador (F12) → pestaña **Network**.
3. Busca la petición `GetContractConsumptionCurve`.
4. En el payload copia `Contract.CacCode`, `Contract.ContractCode`, `Contract.InstallationCode` y `Contract.ContractNumber`.

## Sensores

La integración crea estas entidades bajo el dispositivo **Aqualia Water Meter**:

**Sensores de consumo**

| Sensor | Unidad | Descripción | Se pone unavailable si… |
| --- | --- | --- | --- |
| Consumo total | L | Índice (odómetro) del contador. Compatible con **Energy Dashboard** | Sin datos iniciales |
| Última lectura | L | Valor de la última lectura recibida (puede tener 2-3 días de retraso) | Sin datos iniciales |
| Consumido hoy | L | Suma de lecturas fechadas hoy (0 si Aqualia aún no las envió) | Sin lecturas >7 días |
| Consumido este mes | L | Suma de lecturas del mes actual | Sin lecturas >7 días |
| Consumo diario estimado | L/d | Última lectura dividida entre los días del gap | Sin lecturas >7 días |
| Media 30 días | L/d | Litros de los últimos 30 días entre los días que cubren las lecturas (una lectura agrupada de 3 días pesa 3 días). `unknown` si no hay lecturas en ese plazo | Sin datos iniciales |
| Ratio frente a media | % | Consumo estimado vs media (`unknown` mientras no hay media) | Sin lecturas >7 días |
| Días desde última lectura | d | Días sin lectura nueva de Aqualia | Sin datos iniciales |
| Gap de lectura | d | Días que cubre la última lectura | Sin datos iniciales |
| Fecha de última lectura | timestamp | Fecha/hora de la última lectura | Sin datos iniciales |

> **Nota sobre el retraso:** Aqualia envía lecturas con 2-3 días de retraso y a veces las agrupa
> (p.ej. 3 días sin leer → una sola lectura con el triple del consumo normal). El sensor
> *Consumo diario estimado* divide el valor por el gap para corregirlo. Los sensores derivados
> (hoy, este mes, estimado, ratio) pasan a `unavailable` automáticamente si no llega ninguna
> lectura en más de 7 días, para que las automatizaciones de alerta se activen correctamente.

**Sensores de facturación**

| Sensor | Unidad | Descripción |
| --- | --- | --- |
| Última factura | EUR | Importe de la última factura. Atributos: `latest_invoice_period` ("Ene-Feb / 2026"), `latest_invoice_status` ("Pagado") e `invoice_history` (últimas 12 facturas) |
| Vencimiento factura | timestamp | Fecha de vencimiento de la última factura (útil para automatizaciones de aviso de cobro) |
| Importe pendiente | EUR | Suma de importes sin pagar. 0 € si todo está al día |
| Media de facturas | EUR | Importe medio de las facturas disponibles (referencia bimestral) |
| Precio estimado del agua | EUR/m³ | Coste efectivo medio (cuota fija + variable) por m³. Usado en el Energy Dashboard para calcular el gasto en € |

> **Nota sobre el precio estimado:** no es el precio marginal por m³ de la tarifa, sino el coste real total
> (incluyendo cuotas fijas de servicio, alcantarillado, etc.) dividido entre el volumen consumido en el
> período. Es la cifra correcta para el Energy Dashboard porque refleja lo que pagas realmente por cada
> m³ de media. Se actualiza cada 12 horas. En la primera carga puede tardar unos segundos si la integración
> necesita resolver el identificador de contrato completo.

## Tarjetas

La integración trae tres tarjetas para los dashboards. Se cargan solas al instalarla: no hay que añadir
ningún recurso ni instalar nada más en HACS. Tras actualizar, recarga el navegador (Ctrl+F5) si no
aparecen.

![Tarjetas de Aqualia en tema claro](docs/img/cards-light.png)

| Tarjeta | Qué muestra |
| --- | --- |
| `custom:aqualia-card` | Depósito animado con tu consumo frente a la media de 30 días (azul en la media, turquesa por debajo, ámbar y rojo por encima), indicadores del mes, media, contador y precio, gráfica de los últimos 30 días (las lecturas agrupadas salen rayadas y los picos en naranja) y la última factura |
| `custom:aqualia-compact-card` | Una fila: depósito, litros/día, comparación con tu media y tendencia de 14 días. Pensada para la vista de secciones y el móvil |
| `custom:aqualia-invoice-card` | Última factura, cuenta atrás hasta el vencimiento, estado del pago e histórico de importes |

Añádelas desde **Editar dashboard → Añadir tarjeta** (aparecen como *Aqualia*) o en YAML:

```yaml
type: custom:aqualia-card
# Todo es opcional:
device_id: 0123456789abcdef   # si tienes varios contratos; si no, usa el primero
title: Agua de casa
show_tiles: true
show_chart: true
show_invoice: true
chart_days: 30                 # 7-60
```

```yaml
type: custom:aqualia-compact-card
spark_days: 14                 # 7-30
```

```yaml
type: custom:aqualia-invoice-card
```

Las tarjetas encuentran los sensores por el dispositivo, así que funcionan aunque hayas renombrado los
`entity_id`. Toca cualquier cifra para abrir su historial. Se adaptan al tema claro u oscuro y al idioma
de tu perfil (español o inglés). El editor visual necesita Home Assistant 2024.12 o posterior; en
versiones anteriores se configuran en YAML.

<details>
<summary>Tema oscuro</summary>

![Tarjetas de Aqualia en tema oscuro](docs/img/cards-dark.png)

</details>

Los datos de la gráfica salen del atributo `daily_history` del sensor *Consumo total* (litros por día
de los últimos 60 días; los días repartidos de una lectura agrupada llevan `estimated: true`). Ese
atributo y `invoice_history` no se guardan en la base de datos del recorder.

## Energy Dashboard

### Consumo de agua

Aqualia publica las lecturas con 2-3 días de retraso. Un sensor solo puede registrar el consumo cuando
llega, así que el agua del lunes acabaría apuntada el miércoles. Por eso la integración crea además una
**estadística con la fecha real** de cada día, como hacen las integraciones de compañías eléctricas de
Home Assistant:

1. Ve a **Ajustes → Dashboards → Energía**.
2. En la sección **Agua** añade **«Aqualia <contrato> · consumo de agua»** (es una estadística, no
   una entidad: aparece en la misma lista).

La primera vez importa hasta un año de histórico. Después añade cada día cuando Aqualia lo publica; el
día en curso espera a estar completo. Los días de una lectura agrupada se reparten a partes iguales.

> **No añadas también el sensor *Consumo total*:** el agua se contaría dos veces. Si ya lo tenías en
> el panel, cámbialo por la estadística (las estadísticas antiguas del sensor siguen ahí y no se
> pierden).

El sensor **Consumo total** (índice del contador, `device_class: water`, `state_class: total_increasing`)
sigue existiendo para automatizaciones y gráficas. Sus atributos incluyen `days_since_reading`,
`data_delayed` y `last_update_success` para saber si el valor está actualizado, y se mantiene
disponible aunque la API falle temporalmente, con el último valor conocido.

### Coste del agua (opcional)

Para que el Energy Dashboard muestre el gasto en €:

1. En la configuración del sensor de agua, haz clic en **"Precio de la energía"**.
2. Selecciona **"Usar un sensor de entidad"**.
3. Elige `sensor.aqualia_water_meter_estimated_water_price_aqualia`.

HA multiplicará automáticamente el consumo por el precio estimado y mostrará el coste acumulado en €.

## Notificaciones de nueva factura

Cuando la integración detecta que ha llegado una factura nueva (el período cambia respecto al último conocido), hace dos cosas automáticamente:

1. **Notificación persistente en HA**: Aparece en el panel de notificaciones (icono campana) con el período, importe y fecha de vencimiento.

2. **Evento de Home Assistant `aqualia_new_invoice`**: Puedes usarlo en automatizaciones para recibir la notificación donde quieras (móvil, Telegram, etc.).

**Payload del evento:**

| Campo | Tipo | Ejemplo |
| --- | --- | --- |
| `period` | string | `"Mar-Abr / 2026"` |
| `amount` | float | `52.18` |
| `due_date` | ISO 8601 | `"2026-05-01T00:00:00+00:00"` |

**Ejemplo de automatización (notificación móvil):**

```yaml
automation:
  alias: "Aviso nueva factura Aqualia"
  trigger:
    platform: event
    event_type: aqualia_new_invoice
  action:
    service: notify.mobile_app_tu_telefono
    data:
      title: "💧 Nueva factura Aqualia"
      message: >
        Período: {{ trigger.event.data.period }}
        Importe: {{ trigger.event.data.amount }} €
```

> **Nota:** La detección se hace cada 12 horas (intervalo de refresco de facturas). No se genera notificación en el primer arranque, solo cuando se detecta un cambio real de período.

## Solución de problemas

**Para abrir una incidencia**, adjunta los diagnósticos: **Ajustes → Dispositivos y servicios → Aqualia →
⋮ → Descargar diagnósticos**. El NIF, la contraseña y los códigos del contrato salen ocultos.

**Todos los sensores en `unavailable`.** Mira el estado de la integración en **Ajustes → Dispositivos y
servicios → Aqualia**. Si pone *"Reintentando la configuración"*, el motivo aparece al pasar el ratón:

| Motivo | Qué significa | Qué hacer |
| --- | --- | --- |
| `429 Too Many Requests` / *Login en pausa tras un 429* | Aqualia está limitando los inicios de sesión de tu cuenta | Nada: la integración espera 30 min (o lo que indique Aqualia) antes de volver a intentarlo. No reinicies HA en bucle: cada intento alarga el bloqueo |
| *Credenciales inválidas* | Contraseña cambiada o incorrecta | Usa el aviso de **Reautenticación** |
| *Login sin Token (ResponseCode=…)* o *no se pudo descifrar el login* | Aqualia ha cambiado su login otra vez | Abre un issue con el mensaje completo |

**Versiones anteriores a 0.2.1 dejaron de funcionar en noviembre de 2026**, cuando Aqualia empezó a exigir
el login cifrado. Actualiza desde HACS y reinicia Home Assistant.

**Los valores no cambian durante días.** Es normal: Aqualia publica las lecturas con 2-3 días de retraso.
Revisa el sensor *Días desde última lectura*; los derivados pasan a `unavailable` a partir de 7 días.

**Logs de depuración.** Añade a `configuration.yaml` y reinicia:

```yaml
logger:
  logs:
    custom_components.aqualia: debug
```

## Notas técnicas

- Usa `DataUpdateCoordinator` con llamadas HTTP en executor (cliente `requests` síncrono).
- El login replica el cifrado de la oficina virtual: usuario y contraseña viajan cifrados con RSA-OAEP
  usando la clave pública que publica la propia web, y la respuesta llega cifrada con AES-GCM. Detalles en
  [DOCS.md](DOCS.md).
- Si Aqualia responde `429` al login, no se reintenta: se espera 30 minutos (o el `Retry-After`) antes de
  volver a llamar, para no prolongar el bloqueo.
- El token JWT se renueva automáticamente antes de expirar (margen de 5 minutos).
- Las lecturas de Aqualia pueden llegar con retraso y agrupadas. `daily_normalized` divide el valor por los días del gap para normalizar.
- Si la API devuelve 401, se fuerza un nuevo login y se reintenta una vez.
- Los sensores con datos derivados pasan a `unavailable` tras 7 días sin lectura, lo que permite crear automatizaciones de alerta con el trigger `state → unavailable`.
- Los sensores de consumo y el acumulado **no pasan a `unavailable` por fallos puntuales de la API**: conservan el último valor conocido y añaden el atributo `api_error` si hay un error activo.
- Las facturas se consultan cada 12 horas (endpoint `/invoice/v1/api/invoice/Invoice/GetList`). Si el config entry no tiene los campos del `ContractIdentifier` completo (instalaciones anteriores), el coordinator los resuelve automáticamente desde `GetUserLinkedContracts` sin necesidad de reconfigurar.
- Los sensores *Consumido hoy* y *Consumido este mes* usan la zona horaria configurada en Home
  Assistant, no UTC. Con UTC, una lectura de justo después de medianoche caía en el día anterior.
- Los sensores de importe usan el código ISO 4217 `EUR` como unidad (lo que espera `device_class:
  monetary`), no el símbolo `€`. Si actualizas desde una versión anterior, Home Assistant puede
  preguntar si quieres convertir las estadísticas históricas: acepta la conversión.
- Los nombres de las entidades se traducen mediante `translation_key` (disponibles en español e
  inglés). Los `entity_id` no cambian al actualizar, solo el nombre visible.
- Los datos malformados que devuelve la API ocasionalmente (importes o fechas a `null`, fechas no
  ISO) se descartan con un aviso en el log en lugar de interrumpir la actualización.
- El precio estimado (EUR/m³) se calcula como: `media_facturas / (media_diaria_L × días_período / 1000)`, donde el período bimestral se estima a partir de las fechas de emisión de las facturas disponibles.

## Add-on legacy

La carpeta `aqualia/` conserva el add-on MQTT original, predecesor de esta integración. **No se mantiene y
ya no funciona**: usa el login sin cifrar que Aqualia dejó de aceptar en noviembre de 2026. Si lo usabas,
desinstálalo y pasa a la integración.

## Desarrollo

```bash
pip install -r requirements-test.txt
python3 -m pytest          # tests (no hace falta instalar Home Assistant)
scripts/ci.sh              # CI local completa: pytest + hassfest + HACS
```

- [DEVELOPMENT.md](DEVELOPMENT.md) — entorno, arquitectura, tests y cómo probar en un HA real.
- [DOCS.md](DOCS.md) — referencia de la API de Aqualia.
- [RELEASING.md](RELEASING.md) — CI local y publicación de versiones.
