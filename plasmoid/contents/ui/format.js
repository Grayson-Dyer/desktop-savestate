// Numbers for people: sizes, times, percentages
.pragma library

function size(bytes) {
    const gib = bytes / 1073741824
    if (gib >= 9.95) return Math.round(gib) + " GiB"
    if (gib >= 0.995) return gib.toFixed(1) + " GiB"
    if (bytes >= 1048576) return Math.round(bytes / 1048576) + " MiB"
    return bytes > 0 ? "under 1 MiB" : "0 MiB"
}

function age(seconds) {
    if (seconds < 60) return seconds + " s"
    if (seconds < 3600) return Math.floor(seconds / 60) + " min"
    const h = Math.floor(seconds / 3600), m = Math.floor(seconds % 3600 / 60)
    return h + " h" + (m ? " " + m + " min" : "")
}

function percent(part, whole) {
    return whole > 0 ? Math.round(100 * part / whole) + "%" : ""
}

function count(n, one, many) {
    return n === 1 ? "1 " + one : n + " " + many
}
