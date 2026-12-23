// An app that uses PipeWire itself, with a realtime callback the sound card's cycle waits
// for, as OpenAL (Minecraft), mpv and some games do: it plays a tone, or listens to the
// microphone and keeps a count in a file. For tests/sound.sh.
//   rtplay FREQUENCY | rtplay mic FILE
#include <math.h>
#include <pipewire/pipewire.h>
#include <spa/param/audio/format-utils.h>
#include <stdlib.h>
#include <string.h>

static FILE *count;
static long heard;
static double phase, freq;
static struct pw_stream *stream;

static void on_process(void *data) {
    struct pw_buffer *b = pw_stream_dequeue_buffer(stream);
    if (!b || !b->buffer->datas[0].data) return;
    struct spa_data *d = &b->buffer->datas[0];
    if (count) {
        heard += d->chunk->size / 4;
        rewind(count);
        fprintf(count, "%ld\n", heard);
        fflush(count);
        pw_stream_queue_buffer(stream, b);
        return;
    }
    int16_t *out = d->data;
    int frames = d->maxsize / 4;
    if (b->requested) frames = SPA_MIN((int)b->requested, frames);
    for (int i = 0; i < frames; i++) {
        phase += 2 * M_PI * freq / 48000;
        out[0] = out[1] = (int16_t)(sin(phase) * 8000);
        out += 2;
    }
    d->chunk->offset = 0;
    d->chunk->stride = 4;
    d->chunk->size = frames * 4;
    pw_stream_queue_buffer(stream, b);
}

static const struct pw_stream_events events = { PW_VERSION_STREAM_EVENTS, .process = on_process };

int main(int argc, char **argv) {
    if (strcmp(argv[1], "mic") == 0) count = fopen(argv[2], "w");
    else freq = atof(argv[1]);
    const char *name = count ? "rtlisten" : "rtplay";
    pw_init(&argc, &argv);
    struct pw_main_loop *loop = pw_main_loop_new(NULL);
    stream = pw_stream_new_simple(pw_main_loop_get_loop(loop), name,
        pw_properties_new(PW_KEY_MEDIA_TYPE, "Audio", PW_KEY_MEDIA_CATEGORY, count ? "Capture" : "Playback",
                          PW_KEY_NODE_NAME, name, NULL), &events, NULL);
    uint8_t buffer[1024];
    struct spa_pod_builder b = SPA_POD_BUILDER_INIT(buffer, sizeof(buffer));
    const struct spa_pod *params[1] = { spa_format_audio_raw_build(&b, SPA_PARAM_EnumFormat,
        &SPA_AUDIO_INFO_RAW_INIT(.format = SPA_AUDIO_FORMAT_S16, .channels = 2, .rate = 48000)) };
    pw_stream_connect(stream, count ? PW_DIRECTION_INPUT : PW_DIRECTION_OUTPUT, PW_ID_ANY,
        PW_STREAM_FLAG_AUTOCONNECT | PW_STREAM_FLAG_MAP_BUFFERS | PW_STREAM_FLAG_RT_PROCESS, params, 1);
    pw_main_loop_run(loop);
    return 0;
}
