// A sine through PipeWire itself with a realtime process callback, as SDL, OpenAL, mpv and games do
#include <math.h>
#include <pipewire/pipewire.h>
#include <spa/param/audio/format-utils.h>
#include <stdlib.h>
static double phase, freq;
static struct pw_stream *stream;
static void on_process(void *data) {
    struct pw_buffer *b = pw_stream_dequeue_buffer(stream); if (!b) return;
    struct spa_buffer *buf = b->buffer; int16_t *dst = buf->datas[0].data; if (!dst) return;
    int stride = 4, n = buf->datas[0].maxsize / stride; if (b->requested) n = SPA_MIN((int)b->requested, n);
    for (int i = 0; i < n; i++) { phase += 2 * M_PI * freq / 48000; int16_t v = sin(phase) * 8000; *dst++ = v; *dst++ = v; }
    buf->datas[0].chunk->offset = 0; buf->datas[0].chunk->stride = stride; buf->datas[0].chunk->size = n * stride;
    pw_stream_queue_buffer(stream, b);
}
static const struct pw_stream_events events = { PW_VERSION_STREAM_EVENTS, .process = on_process };
int main(int argc, char **argv) {
    freq = atof(argv[1]); pw_init(&argc, &argv);
    struct pw_main_loop *loop = pw_main_loop_new(NULL);
    stream = pw_stream_new_simple(pw_main_loop_get_loop(loop), "rtplay", pw_properties_new(PW_KEY_MEDIA_TYPE, "Audio",
        PW_KEY_MEDIA_CATEGORY, "Playback", PW_KEY_MEDIA_ROLE, "Game", PW_KEY_NODE_NAME, "rtplay", PW_KEY_TARGET_OBJECT, "testsink", NULL), &events, NULL);
    uint8_t buffer[1024]; struct spa_pod_builder b = SPA_POD_BUILDER_INIT(buffer, sizeof(buffer));
    const struct spa_pod *params[1] = { spa_format_audio_raw_build(&b, SPA_PARAM_EnumFormat,
        &SPA_AUDIO_INFO_RAW_INIT(.format = SPA_AUDIO_FORMAT_S16, .channels = 2, .rate = 48000)) };
    pw_stream_connect(stream, PW_DIRECTION_OUTPUT, PW_ID_ANY, PW_STREAM_FLAG_AUTOCONNECT | PW_STREAM_FLAG_MAP_BUFFERS | PW_STREAM_FLAG_RT_PROCESS, params, 1);
    pw_main_loop_run(loop); return 0;
}
