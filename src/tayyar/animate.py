"""Matplotlib animation renderer for Tayyar simulation traces and vehicle positions."""

from __future__ import annotations

import csv
import shutil
from collections import defaultdict
from pathlib import Path

from tayyar.network import Network, load_network

_DIRECTION_OFFSET: dict[str, tuple[float, float]] = {
    "E": (0.0, -0.04),
    "W": (0.0, 0.04),
    "S": (-0.04, 0.0),
    "N": (0.04, 0.0),
}

_APPROACH_LABEL_OFFSET: dict[str, tuple[float, float]] = {
    "N": (0.09, 0.14),
    "S": (-0.09, -0.14),
    "E": (-0.14, -0.09),
    "W": (0.14, 0.09),
}

_ENTRY_DIR_VEC: dict[str, tuple[float, float]] = {
    "E": (-0.85, 0.0),
    "W": (0.85, 0.0),
    "S": (0.0, 0.85),
    "N": (0.0, -0.85),
}

_EXIT_DIR_VEC: dict[str, tuple[float, float]] = {
    "E": (0.85, 0.0),
    "W": (-0.85, 0.0),
    "S": (0.0, -0.85),
    "N": (0.0, 0.85),
}


def _compute_layout(
    network: Network,
) -> tuple[dict[str, tuple[float, float]], dict[str, tuple[float, float]]]:
    rows = [int(inter[1]) for inter in network.intersections]
    max_row = max(rows) if rows else 0
    node_coords = {
        inter: (float(int(inter[2])), float(max_row - int(inter[1])))
        for inter in network.intersections
    }

    boundary_coords: dict[str, tuple[float, float]] = {}
    for lk in network.links:
        if lk.from_ is None and lk.to is not None:
            nx, ny = node_coords[lk.to]
            dx, dy = _ENTRY_DIR_VEC[lk.direction]
            boundary_coords[lk.id] = (nx + dx, ny + dy)
        elif lk.from_ is not None and lk.to is None:
            nx, ny = node_coords[lk.from_]
            dx, dy = _EXIT_DIR_VEC[lk.direction]
            boundary_coords[lk.id] = (nx + dx, ny + dy)
    return node_coords, boundary_coords


def _link_endpoints(
    link_id: str,
    network: Network,
    node_coords: dict[str, tuple[float, float]],
    boundary_coords: dict[str, tuple[float, float]],
) -> tuple[tuple[float, float], tuple[float, float]]:
    lk = network.link_by_id(link_id)
    if lk.from_ is not None and lk.to is not None:
        p0 = node_coords[lk.from_]
        p1 = node_coords[lk.to]
    elif lk.from_ is None and lk.to is not None:
        p0 = boundary_coords[link_id]
        p1 = node_coords[lk.to]
    elif lk.from_ is not None and lk.to is None:
        p0 = node_coords[lk.from_]
        p1 = boundary_coords[link_id]
    else:
        raise ValueError(f"Link {link_id!r} has both endpoints null")
    ox, oy = _DIRECTION_OFFSET[lk.direction]
    return (p0[0] + ox, p0[1] + oy), (p1[0] + ox, p1[1] + oy)


def _corridor_color(link_id: str) -> str:
    if any(tag in link_id for tag in ("W0", "E0", "I00-I01", "I01-I00")):
        return "#d95f02"  # Corridor A (busy)
    if any(tag in link_id for tag in ("W1", "E1", "I10-I11", "I11-I10")):
        return "#1b9e77"  # Corridor B (light)
    return "#7570b3"  # Cross streets


def animate(
    trace_path: str,
    out_path: str,
    *,
    stride: int = 10,
    network_path: str = "configs/network_grid2x2.json",
) -> None:
    """Render an MP4 (or GIF fallback) animation from trace.csv and sibling positions.csv."""
    if stride < 1:
        raise ValueError(f"stride must be >= 1, got {stride}")

    trace_file = Path(trace_path)
    if not trace_file.is_file():
        raise FileNotFoundError(f"Trace file not found: {trace_file}")

    positions_file = trace_file.with_name("positions.csv")
    if not positions_file.is_file():
        raise FileNotFoundError(
            f"Missing positions.csv beside trace file (expected at {positions_file})"
        )

    net_file = Path(network_path)
    if not net_file.is_file():
        repo_root = Path(__file__).resolve().parent.parent.parent
        net_file = repo_root / network_path
    network = load_network(str(net_file))
    node_coords, boundary_coords = _compute_layout(network)
    known_links = {lk.id for lk in network.links}

    trace_by_tick: dict[int, dict[str, str]] = defaultdict(dict)
    policy_name = ""
    seed_val = ""
    with trace_file.open("r", newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            inter = row["intersection"]
            if inter not in node_coords:
                raise ValueError(
                    f"Network '{network_path}' does not match trace '{trace_file}': "
                    f"unknown intersection {inter!r}. Pass --network <path> matching the run."
                )
            t = int(row["tick"])
            trace_by_tick[t][inter] = row["state"]
            if not policy_name:
                policy_name = row["policy"]
                seed_val = row["seed"]

    queues_by_tick: dict[int, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    transit_by_tick: dict[int, list[tuple[float, float, str]]] = defaultdict(list)

    with positions_file.open("r", newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            t = int(row["tick"])
            if t % stride != 0:
                continue
            state = row["state"]
            link_id = row["link"]
            if link_id not in known_links:
                raise ValueError(
                    f"Network '{network_path}' does not match positions '{positions_file}': "
                    f"unknown link {link_id!r}. Pass --network <path> matching the run."
                )
            if state == "QUEUED":
                ap = network.approach_for_link(link_id)
                if ap is not None:
                    queues_by_tick[t][ap.id] += 1
            elif state == "IN_TRANSIT":
                lk = network.link_by_id(link_id)
                remaining = int(row["remaining"])
                frac = max(0.0, min(1.0, (lk.travel_ticks - remaining) / lk.travel_ticks))
                p0, p1 = _link_endpoints(link_id, network, node_coords, boundary_coords)
                x = p0[0] + frac * (p1[0] - p0[0])
                y = p0[1] + frac * (p1[1] - p0[1])
                transit_by_tick[t].append((x, y, _corridor_color(link_id)))

    ticks = sorted(t for t in trace_by_tick.keys() if t % stride == 0)
    if not ticks:
        raise ValueError("No traced ticks available for animation")

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import animation as mpl_anim
    from matplotlib.lines import Line2D
    from matplotlib.patches import Rectangle

    all_pts = list(node_coords.values()) + list(boundary_coords.values())
    xs = [p[0] for p in all_pts]
    ys = [p[1] for p in all_pts]

    fig, ax = plt.subplots(figsize=(8, 7.5), dpi=120)
    ax.set_xlim(min(xs) - 0.25, max(xs) + 0.25)
    ax.set_ylim(min(ys) - 0.25, max(ys) + 0.25)
    ax.set_aspect("equal")
    ax.axis("off")

    # Draw static road links with corridor coloring
    for lk in network.links:
        p0, p1 = _link_endpoints(lk.id, network, node_coords, boundary_coords)
        ax.plot(
            [p0[0], p1[0]],
            [p0[1], p1[1]],
            color=_corridor_color(lk.id),
            linewidth=2.2,
            alpha=0.55,
            zorder=1,
        )

    # Legend for Corridor A (busy), Corridor B (light), and Cross Streets
    legend_handles = [
        Line2D([0], [0], color="#d95f02", lw=3, label="Corridor A (busy)"),
        Line2D([0], [0], color="#1b9e77", lw=3, label="Corridor B (light)"),
        Line2D([0], [0], color="#7570b3", lw=3, label="Cross streets"),
    ]
    ax.legend(handles=legend_handles, loc="upper right", frameon=True, fontsize=9)

    # Intersection squares and labels
    sq_size = 0.22
    patches: dict[str, Rectangle] = {}
    sq_texts: dict[str, plt.Text] = {}
    for inter, (nx, ny) in node_coords.items():
        rect = Rectangle(
            (nx - sq_size / 2, ny - sq_size / 2),
            sq_size,
            sq_size,
            facecolor="#2ecc71",
            edgecolor="#1e272e",
            linewidth=1.5,
            zorder=3,
        )
        ax.add_patch(rect)
        patches[inter] = rect
        sq_texts[inter] = ax.text(
            nx,
            ny,
            f"{inter}\nNS",
            ha="center",
            va="center",
            fontsize=8,
            fontweight="bold",
            color="#ffffff",
            zorder=4,
        )

    # Approach queue labels
    q_texts: dict[str, plt.Text] = {}
    for ap in network.approaches:
        nx, ny = node_coords[ap.intersection]
        dx, dy = _APPROACH_LABEL_OFFSET[ap.direction]
        q_texts[ap.id] = ax.text(
            nx + dx,
            ny + dy,
            "0",
            ha="center",
            va="center",
            fontsize=8,
            color="#111111",
            bbox={"boxstyle": "round,pad=0.15", "facecolor": "#f5f6fa", "edgecolor": "#dcdde1"},
            zorder=5,
        )

    scatter = ax.scatter([], [], s=28, zorder=6)
    caption = ax.set_title("", fontsize=11, pad=10)

    def _update(frame_idx: int):
        t = ticks[frame_idx]
        states = trace_by_tick[t]
        for inter, rect in patches.items():
            st = states.get(inter, "GREEN_NS")
            is_green = st.startswith("GREEN_")
            served = "NS" if "NS" in st else "EW"
            rect.set_facecolor("#27ae60" if is_green else "#c0392b")
            sq_texts[inter].set_text(f"{inter}\n{served}")

        q_map = queues_by_tick.get(t, {})
        for ap_id, txt in q_texts.items():
            txt.set_text(str(q_map.get(ap_id, 0)))

        pts = transit_by_tick.get(t, [])
        if pts:
            scatter.set_offsets([(p[0], p[1]) for p in pts])
            scatter.set_facecolors([p[2] for p in pts])
        else:
            scatter.set_offsets([[float("nan"), float("nan")]])

        caption.set_text(f"Tayyar | policy={policy_name} | seed={seed_val} | tick={t}")
        return list(patches.values()) + list(sq_texts.values()) + list(q_texts.values()) + [scatter, caption]

    anim = mpl_anim.FuncAnimation(fig, _update, frames=len(ticks), interval=100, blit=False)

    out_file = Path(out_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    use_gif = out_file.suffix.lower() == ".gif"

    if not use_gif and shutil.which("ffmpeg") and mpl_anim.FFMpegWriter.isAvailable():
        writer = mpl_anim.FFMpegWriter(fps=10)
        anim.save(str(out_file), writer=writer)
    else:
        if not use_gif:
            out_file = out_file.with_suffix(".gif")
            print(f"ffmpeg not available; falling back to GIF via PillowWriter at {out_file}")
        writer = mpl_anim.PillowWriter(fps=10)
        anim.save(str(out_file), writer=writer)

    plt.close(fig)
