# Журнал Нулевого пространства · Белый океан

Выгрузка из симуляции с виртуальными часами по [§13.5 технического референса](KENOSIS-Technical-Reference.md#135-как-оформлять-новые-журналы).
Габриэл касается воды, включает потерю квитанций командой `обрыв` и предлагает разделить холод. Через шесть секунд он запрашивает `журнал`.

```text
QUALIA SESSION / DEMO-042
FLN-04 / OCEAN / GENERATION 12

ENVIRONMENT:              NULL SPACE
SPACE ACCESS:             OPEN
OBSERVED INTEGRITY:       INTACT
OBSERVER PRESENCE:        PRESENT
SESSION STATE:            OPEN
RUNTIME:                  5.0.14
CLOCK:                    COORDINATOR / MONOTONIC
NOW:                      7000 ms
GRANT:                    G-1 / REVISION 1
GRANT STATE:              OPEN
VALID UNTIL:              9000 ms
TIME REMAINING:           2000 ms

SCENE MEMBERS:            2
SUBJECT A:                GABRIEL
SUBJECT B:                PROVIDENCE
SCENE ONLY:               NONE
ACTIVE PARTICIPANTS:      2
MUTUAL CONSENT:           CONFIRMED

QUALIA PROTOCOL:          ACTIVE
PROTOCOL LEVEL:           Q-1 / SENSORY
MODE:                     SYNAPSIS
ANCHOR A:                 ARK
ANCHOR B:                 ARK
IDENTITY SEPARATION:      STABLE

SCENE EVENT:              WATER-3
ACT:                      A-1
EXPERIENCE ORIGIN:        GABRIEL
EXPERIENCE PARTICIPANTS:  2
SCOPE:                    THERMAL.COLD.RIGHT_HAND
ACT STATUS:               IN_DOUBT
ACTS REMAINING:           0
MEMORY TRANSFER:          NONE
PAYLOAD RECORDING:        OFF
REPLAY:                   DISABLED
```

Квитанций недостаточно для установления исхода. Повтор акта заблокирован.

```text
QUALIA EVENTS / DEMO-042
FLN-04 / OCEAN / GENERATION 12
ELAPSED / SESSION START / COORDINATOR 0 ms

+00:00.000   [INFO]   ENTER-1 / GABRIEL
+00:00.000   [INFO]   ENTER-2 / PROVIDENCE
+00:00.000   [INFO]   WATER-3 / GABRIEL
+00:01.000   [INFO]   G-1 / REVISION 1 proposed / Q-1 / SYNAPSIS / SOURCE GABRIEL
+00:01.200   [INFO]   G-1 / REVISION 1 / GABRIEL / Consent confirmed
+00:01.700   [INFO]   G-1 / REVISION 1 / PROVIDENCE / Consent confirmed
+00:01.700   [INFO]   G-1 / REVISION 1 / Grant active
+00:01.700   [INFO]   A-1 admitted / G-1 / REVISION 1 / THERMAL.COLD.RIGHT_HAND
+00:05.740   [INFO]   A-1 / GABRIEL / APPLIED
+00:05.740   [WARN]   A-1 / PROVIDENCE / Receipt unavailable
+00:05.740   [WARN]   A-1 / IN_DOUBT
+00:05.740   [INFO]   A-1 / Replay blocked
```

Время отсчитывается от начала встречи. При совпадении отметок сохранён порядок событий.

```text
NODE REPORT / DEMO-042
FLN-04 / OCEAN / GENERATION 12
COUNTERS / QS-017 + QUALIA

GABRIEL TRANSPORT                     OPEN
CONNECTIONS                              2
REMAINING CANDIDATES                     2
UNRESOLVED CONTEXTS                      0
PENDING ACTS                             1
CONTEXT REVIEW                     PROTECT
RESOURCE RELEASE            NOT AUTHORIZED
```

Счётчики относятся ко всему пространству. Координатор не выдаёт разрешение на освобождение ресурсов.

## После команды `уйти`

```text
NODE REPORT / DEMO-042
FLN-04 / OCEAN / GENERATION 12
COUNTERS / QS-017 + QUALIA

GABRIEL TRANSPORT                   CLOSED
CONNECTIONS                              1
REMAINING CANDIDATES                     1
UNRESOLVED CONTEXTS                      0
PENDING ACTS                             1
CONTEXT REVIEW                     PROTECT
RESOURCE RELEASE            NOT AUTHORIZED
```

Счётчики относятся ко всему пространству. Координатор не выдаёт разрешение на освобождение ресурсов.

Габриэл вышел. Провиденс осталась в Белом океане, поэтому реестр по-прежнему учитывает одного кандидата. Выход Габриэла не разрешает неопределённость с квитанцией.
