// Run by Node (22+) for the lifetime of a monitored ComfyUI instance.
// video.generate() submits jobs with this client ID. Never forward preview bytes,
// workflow inputs, output filenames or error messages to the monitor.
const port = Number(process.argv[2])
if (!Number.isInteger(port) || port < 18000 || port >= 19000 || typeof WebSocket !== "function")
    process.exit(1)

function connect() {
    const socket = new WebSocket("ws://127.0.0.1:" + port + "/ws?clientId=raytone-models")
    let current = {}
    socket.onmessage = ({ data }) => {
        if (typeof data !== "string") return
        let message
        try { message = JSON.parse(data) } catch { return }
        const { type, data: d } = message || {}
        if (!d || typeof d.prompt_id !== "string") return
        if (type === "execution_start") {
            current = { job: d.prompt_id, start: Date.now() }
        } else if (type === "progress" && Number.isInteger(d.value) && Number.isInteger(d.max)
                   && d.value >= 0 && d.max > 0 && d.value <= d.max) {
            if (current.job !== d.prompt_id) current = { job: d.prompt_id }
            Object.assign(current, { node: String(d.node), step: d.value, steps: d.max })
        } else if (["execution_success", "execution_error", "execution_interrupted"].includes(type)) {
            current = {}
        } else return
        console.log(JSON.stringify(current))
    }
    socket.onerror = socket.onclose = () => {
        socket.onerror = socket.onclose = null
        console.log("{}")
        setTimeout(connect, 3000)
    }
}
connect()
