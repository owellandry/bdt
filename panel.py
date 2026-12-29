"""Panel HTML local sin dependencias de red."""

from datetime import UTC, datetime
from html import escape


def hora(t):
    return datetime.fromtimestamp(t, UTC).strftime("%H:%M:%S")


def cambio(value, fmt="+.5f"):
    return f'<b class="{"pos" if value > 0 else "neg" if value < 0 else ""}">{value:{fmt}}</b>'


def tabla(titles, rows):
    return (
        '<div class="scroll"><table><thead><tr>'
        + "".join(f"<th>{x}</th>" for x in titles)
        + "</tr></thead><tbody>"
        + "".join(
            "<tr>" + "".join(f"<td>{x}</td>" for x in row) + "</tr>" for row in rows
        )
        + "</tbody></table></div>"
    )


def panel(out, bots, stats, series, complete):
    b = bots["ajustada"]
    s = b.summary()
    refresh = "" if complete else '<meta http-equiv="refresh" content="10">'
    name = escape(out.name)
    html = (
        """<!doctype html><html lang="es"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Laboratorio · SOL</title>
    <style>
    *{box-sizing:border-box}body{margin:auto;max-width:1040px;padding:4vw 24px;background:#0c1420;color:#edf4ff;font:15px/1.55 system-ui;font-variant-numeric:tabular-nums}
    header,.cards{display:flex;justify-content:space-between;flex-wrap:wrap;gap:12px}
    header{color:#8ee6de;letter-spacing:1.5px;font-size:12px}
    h1{font-size:clamp(24px,4vw,40px);letter-spacing:-1px;margin:20px 0 0}h2{font-size:18px;margin-top:30px}
    section,article{background:#142133;padding:20px;border:1px solid #26364b;border-radius:14px}
    article{flex:1;min-width:164px}section{margin-top:14px}
    strong{display:block;font-size:24px}p,small,th{color:#aabdd2}p{margin:5px 0 18px}
    table{width:100%;border-collapse:collapse;white-space:nowrap;text-align:right}
    .scroll{overflow:auto}td,th{padding:10px 12px;border-bottom:1px solid #273950}
    th{font-size:12px}td:first-child,th:first-child{text-align:left}
    .pos{color:#68e5be}.neg{color:#ff9b91}svg{display:block;width:100%}
    a{color:#9bd0ff}footer{margin:32px 0;color:#9db5ce}
    </style>"""
        + refresh
    )
    status = "FINALIZADO" if complete else "CAPTURA PARCIAL"
    html += f"""<header><span>PUMP.FUN &nbsp; / &nbsp; SIMULACIÓN · SOL</span><span>{name} · {status}</span></header>
    <h1>Patrimonio {cambio(b.equity - 1, "+.2%")}</h1>
    <p>Regla ajustada · {stats["eventos"]:,} eventos · {stats["tokens"]} tokens · {hora(stats["inicio"])} – {hora(stats["fin"])} UTC</p>
    <div class="cards">"""
    for title, val in [
        ("Patrimonio estimado", f"{b.equity:.5f}"),
        ("Efectivo", f"{b.cash:.5f}"),
        ("Neto cerrado", cambio(s["neto_cerrado"])),
        ("Neto abierto", cambio(s["neto_abierto"])),
    ]:
        html += f"<article><small>{title}</small><strong>{val}</strong></article>"
    points = [(stats["inicio"], 1.0)] + [(r[0], r[1]) for r in series]
    end = max(0.01, stats["fin"] - stats["inicio"])
    span = max(0.001, max(abs(v - 1) for t, v in points))
    lines = []
    gaps = 0
    prev = None
    for t, v in points:
        jump = prev is not None and t - prev > 5
        gaps += int(jump)
        command = "M" if prev is None or jump else "L"
        lines.append(
            f"{command}{10 + 880 * (t - stats['inicio']) / end:.2f},{96 - 85 * (v - 1) / span:.2f}"
        )
        prev = t
    coords = " ".join(lines)
    buys = {}
    times = []
    for t, key, act, *_ in b.log:
        if act == "compra":
            buys[key] = t
        elif act == "venta":
            times.append(t - buys.pop(key))
    note = (
        f"De {min(times):.1f} a {max(times):.1f} s entre compra y venta."
        if times
        else "Sin ventas cerradas."
    )
    risk = (
        "Nuevas entradas bloqueadas por riesgo."
        if b.halted
        else "Freno de riesgo inactivo."
    )
    html += f"</div><p>{note} {risk} Si las abiertas pierden todo su valor, el resultado sería {cambio(b.cash - 1, '+.2%')}.</p><div>"
    html += f"""</div><section><header><span>EVOLUCIÓN DEL PATRIMONIO</span><span>CAÍDA MÁXIMA {b.dd:.2%}</span></header>
    <svg viewBox="0 0 900 192" role="img" aria-label="Patrimonio respecto a un SOL inicial">
    <path d="M10,96H890" stroke="#758ba3" stroke-dasharray="5 6"/>
    <path d="{coords}" fill="none" stroke="#6ed7dc" stroke-width="2.4"/></svg>
    <small>La línea discontinua indica el saldo inicial de 1 SOL. Escala vertical ±{span:.2%}. Se omiten {gaps} intervalos de más de 5 s sin muestras. Sin precio reciente, se reserva todo el coste.</small></section>
    <h2>Comparación por escenario</h2>"""
    rows = []
    for key, x in bots.items():
        rows.append(
            [
                key.replace("_", " ").capitalize(),
                len(x.closed),
                len(x.open),
                x.summary()["sin_precio"],
                cambio(x.equity - 1, "+.2%"),
                f"{x.dd:.2%}",
                "Activo" if x.halted else "Inactivo",
            ]
        )
    html += tabla(
        [
            "Regla",
            "Ventas",
            "Abiertas",
            "Sin precio",
            "Resultado",
            "Caída máx.",
            "Freno",
        ],
        rows,
    )
    html += "<h2>Posiciones abiertas · ajustada</h2>"
    if b.open:
        html += tabla(
            ["Token (hex)", "Edad", "Coste", "Recuperable", "Neto estimado"],
            [
                [
                    k.hex()[:12],
                    f"{b.t - p.entered:.1f} s",
                    f"{p.cost:.5f}",
                    f"{p.mark(b.t):.5f}",
                    cambio(p.mark(b.t) - p.cost),
                ]
                for k, p in b.open.items()
            ],
        )
    else:
        html += "<p>Sin posiciones abiertas.</p>"
    html += "<h2>Últimos movimientos · ajustada</h2>"
    html += tabla(
        ["UTC", "Token (hex)", "Acción", "Neto o gasto", "Efectivo", "Patrimonio"],
        [
            [
                hora(t),
                k[:12],
                a.replace("_", " "),
                cambio(v) if v else "—",
                f"{c:.5f}",
                f"{eq:.5f}",
            ]
            for t, k, a, v, c, eq in b.log[-20:][::-1]
        ],
    )
    html += '<footer>Las ventas incluyen el coste de sus reintentos. El freno bloquea compras nuevas. Todas las cifras son simuladas. <a href="resumen.csv">Ver CSV</a></footer></html>'
    tmp = out / "panel.tmp"
    tmp.write_text(html, encoding="utf-8")
    tmp.replace(out / "panel.html")
