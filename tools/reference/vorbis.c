/* Verification only. Ask libvorbisfile directly for floats, with no s16 stage. */
#include <stdio.h>
#include <vorbis/vorbisfile.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

int main(int argc, char **argv)
{
    OggVorbis_File file;
    if (argc != 2 || ov_fopen(argv[1], &file) != 0) return 1;
    int status = 1;
    vorbis_info *info = ov_info(&file, 0);
    if (!info || info->channels < 1 || info->channels > 2 || ov_streams(&file) != 1) goto done;
#ifdef _WIN32
    _setmode(_fileno(stdout), _O_BINARY);
#endif
    for (;;) {
        float **planes;
        float interleaved[1024];
        int link = 0;
        long count = ov_read_float(&file, &planes, 512, &link);
        if (count < 0 || count > 512 || link != 0) goto done;
        if (count == 0) break;
        size_t used = 0;
        for (long i = 0; i < count; ++i) {
            for (int c = 0; c < info->channels; ++c) interleaved[used++] = planes[c][i];
        }
        if (fwrite(interleaved, sizeof(float), used, stdout) != used) goto done;
    }
    status = fflush(stdout) != 0;
done:
    ov_clear(&file);
    return status;
}
