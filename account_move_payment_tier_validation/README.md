# Facturas de proveedor - Aprobación de pago por niveles

Bloquea el **pago** (no la confirmación) de las facturas de proveedor hasta que las apruebe el
aprobador definido en el proveedor. Usa el motor de aprobaciones de OCA
[base_tier_validation](https://github.com/OCA/server-ux/tree/18.0/base_tier_validation), el mismo
de los expedientes.

## Cómo funciona

1. En el proveedor (pestaña *Ventas y compras*, sección *Compra*) se carga el **Aprobador de
   pagos**. Es por compañía.
2. La factura toma ese aprobador (campo **Aprobador del pago**, editable mientras está en borrador).
   Si al confirmar la factura no tiene aprobador (por ejemplo, un borrador cargado antes de
   definirlo en el proveedor), lo toma del proveedor en ese momento.
3. Al **confirmar**, si la factura tiene aprobador, se contabiliza normalmente (entra al Libro IVA
   Compras en su fecha contable), se pide la aprobación automáticamente y el pago queda
   **Bloqueado** (el bloqueo nativo de Odoo).
4. Cuando el aprobador aprueba, el pago se desbloquea solo. Si rechaza, sigue bloqueado.

Mientras el pago está bloqueado no se puede pagar por ningún camino: botón *Pagar*, pago desde la
lista, conciliación bancaria o manual. Sí se puede compensar con una nota de crédito.

Detalles:

- Volver la factura a borrador borra la aprobación y el bloqueo; al confirmarla de nuevo se pide
  otra vez.
- Con la aprobación en curso (o ya aprobada) no se pueden cambiar proveedor, cuenta bancaria,
  aprobador, referencia de pago, moneda, plazos ni líneas. Para eso hay que volver a borrador.
- **Reiniciar validación** (solo administradores de contabilidad) descarta lo aprobado o rechazado
  y vuelve a pedir la aprobación en el acto: el pago queda bloqueado hasta la nueva aprobación.
- El desbloqueo manual (botón nativo) no levanta un bloqueo de aprobación pendiente o rechazada.
- Un bloqueo puesto a mano por un usuario también impide pagar (Odoo 18 solo ocultaba el botón).
- Las facturas sin aprobador al confirmar no se bloquean.
- **Solicitar validación** aparece solo si la factura confirmada tiene aprobador y no tiene una
  aprobación en curso: facturas confirmadas antes de instalar el módulo, o a las que se les cargó
  el aprobador a mano después de confirmar. Hasta que se pide, el pago no se bloquea; al pedirla,
  se bloquea.
- Si una factura quedó bloqueada por aprobación sin una aprobación en curso, el formulario lo
  avisa y explica qué falta.

## Dónde se aprueba

- **Contabilidad > Proveedores > Pagos por aprobar**: las facturas que le toca aprobar al usuario
  (filtro *Pendientes de mi aprobación*). Con el filtro *Aprobados por mí* se ve el historial.
- **Ícono de aprobaciones de la barra superior** (de `base_tier_validation`): pendientes del
  usuario por tipo de documento.
- **Contabilidad > Proveedores > Facturas**: mismos filtros, más *Pago en aprobación*, *Pago
  rechazado* y *Pago bloqueado*, y las columnas *Aprobador del pago* y *Aprobación del pago*.
- Con la app **Mis aprobaciones**
  ([tier-validation-apps](https://github.com/aceleradora-la/tier-validation-apps)), en su bandeja,
  junto con el resto de las aprobaciones.

**Aprobación masiva:** seleccionar facturas en la lista → *Acciones* → **Aprobar pago**. Aprueba
solo las que le tocan al usuario; las que exigen comentario se aprueban de a una desde la factura.
Desde la app Mis aprobaciones se usa su botón *Aprobar seleccionadas*, que sirve para cualquier
tipo de documento.

## Permisos del aprobador

El aprobador necesita poder leer las facturas que aprueba; no necesita permiso de escritura. Sin
ese permiso le da *Error de acceso* en cualquier pantalla, porque el ícono de aprobaciones busca
sus pendientes con su usuario. Dos opciones:

- **Aprobador de pagos** (grupo de este módulo, en la ficha del usuario): ve en solo lectura
  únicamente las facturas en las que figura como revisor, estén pendientes, en espera de su turno
  o ya firmadas. No ve el resto de la contabilidad ni el menú de Contabilidad: entra por el ícono
  de aprobaciones o por la app Mis aprobaciones.
- **Contabilidad: solo lectura** (o superior): ve toda la contabilidad y el menú *Pagos por
  aprobar*.

Los grupos se suman: quien tiene los dos ve todo.

## Configuración

Se instala una regla en *Ajustes > Técnico > Tier Validations > Tier Definition*:
**Aprobación del pago (aprobador del proveedor)**, para facturas y recibos de proveedor con
aprobador. Se puede editar: dominio (por ejemplo, solo arriba de cierto monto), comentario
obligatorio, avisos por correo, o sumar más niveles (otra regla con secuencia distinta, por
ejemplo Tesorería para montos altos).

### Varios niveles

Para que alguien valide antes que el aprobador del proveedor (por ejemplo, según una etiqueta
del contacto):

1. Crear otra regla sobre *Asiento contable* con el dominio que corresponda (*Tipo* en factura o
   recibo de proveedor y, por ejemplo, *Contacto > Etiquetas*) y su revisor.
2. Darle una **secuencia mayor** que la de la regla del proveedor: firma primero la regla de
   mayor secuencia.
3. Tildar **Aprobar por secuencia** en las dos reglas; si no, el aprobador del proveedor puede
   firmar sin esperar.

El pago se desbloquea recién con la última firma. Los mensajes de pago bloqueado nombran a quien
tiene la firma en ese momento (o a quien rechazó), no al aprobador del proveedor. Las reglas se
evalúan al confirmar la factura: cambiar después la etiqueta del contacto no modifica las
aprobaciones ya pedidas.

## Dependencias

- account
- base_tier_validation (OCA server-ux)

No usar junto con `account_move_tier_validation` de OCA: ese módulo bloquea la confirmación y los
dos montan la validación sobre `account.move`.

## Versiones de Odoo

Escrito para 18.0 sin APIs que cambian en 19.0. En Odoo 19 el bloqueo de pago nativo ya se respeta
en el asistente de pagos; el control de conciliación de este módulo lo extiende a los demás
caminos. La migración depende de que exista `base_tier_validation` 19.0 (ver
`MIGRACION_ODOO_19.md`).
