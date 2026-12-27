/* SPDX-License-Identifier: GPL-2.0-only
 * Synthetic virtio test device only; all persistent state is in a new host file. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <unistd.h>
#include <sys/reboot.h>

static void check(int yes, const char *why)
{
    if (!yes) {
        perror(why);
        puts("POWER_CONTROL=FAIL");
        reboot(RB_POWER_OFF);
        for (;;) pause();
    }
}

static void text_file(const char *path, const char *value)
{
    int fd = open(path, O_RDONLY);
    char b[64] = {0};
    check(fd >= 0 && read(fd, b, sizeof(b) - 1) > 0 && !strcmp(b, value), path);
    close(fd);
}

int main(void)
{
    if (getpid() != 1)
        return 125;
    setbuf(stdout, NULL);
    check(!mount("devtmpfs", "/dev", "devtmpfs", 0, NULL) || errno == EBUSY, "devtmpfs");
    check(!mount("sysfs", "/sys", "sysfs", 0, NULL), "sysfs");
    text_file("/sys/block/vda/queue/write_cache", "write back\n");
    text_file("/sys/block/vda/queue/fua", "0\n");
    puts("POWER_DEVICE=write-back/no-fua");
    int mode = open("/fence", O_RDONLY);
    char fence;
    check(mode >= 0 && read(mode, &fence, 1) == 1, "mode");
    close(mode);
    int fd = open("/dev/vda", O_RDWR | O_DIRECT);
    unsigned char *buf = NULL;
    check(fd >= 0 && !posix_memalign((void **)&buf, 4096, 4096), "device");
    memset(buf, 'A', 4096);
    check(pwrite(fd, buf, 4096, 4096) == 4096, "first write");
    if (fence == '1')
        check(!fsync(fd), "explicit flush");
    memset(buf, 'B', 4096);
    check(pwrite(fd, buf, 4096, 8192) == 4096, "second write");
    memset(buf, 0, 4096);
    check(pread(fd, buf, 4096, 8192) == 4096, "direct raw readback");
    for (size_t i = 0; i < 4096; ++i)
        check(buf[i] == 'B', "visible payload not stable proof");
    puts("POWER_CONTROL=ACK");
    for (;;) pause();
}
