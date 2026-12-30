/* SPDX-License-Identifier: GPL-2.0-only */
/* Native host research API. Synthetic backing only, not a kernel ABI. */
#ifndef ROADNTFS_GATE_H
#define ROADNTFS_GATE_H
#include <pthread.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

enum { PAGE_BYTES=4096, SECTOR_BYTES=512, DATA_SLOTS=8, IMAGE_BYTES=1024*1024,
       MAX_PLAN=DATA_SLOTS };
enum contract { PRIVATE_MEDIATED, NORMAL_MOUNT_ASSUMPTION };
enum phase { IDLE, QUALIFY, OWNER, FENCE, FENCED, DRAIN };
enum fault { NO_FAULT, WRITE_EIO, SHORT_WRITE, FLUSH_EIO };

struct backing;
struct gate;
struct incarnation { uint64_t random[2], pid, serial; };
struct certificate { struct incarnation instance; uint64_t generation, scan; };
struct lease_token { struct incarnation instance; uint64_t generation, scan, lease; };
struct write_spec { unsigned data_slot; uint8_t bytes[PAGE_BYTES]; };

struct barrier {
    pthread_mutex_t lock;
    pthread_cond_t cv;
    bool entered, released;
};
/* Test-only lower-I/O hooks; no arbitrary backing path/descriptor accepted. */
struct io_hook { enum fault fault; struct barrier *barrier; };
struct stats {
    uint64_t scan_starts, scan_bytes, valid_scans, authority_checks;
    uint64_t owner_submits, lower_writes, lower_fsyncs, checked_acks;
    uint64_t invalidations, external_submits, rejected;
};
struct observation {
    enum phase phase;
    uint64_t generation;
    unsigned submitted, inflight, complete, unknown;
    bool certified, fence_pending, exhausted;
    struct stats stats;
};

size_t data_offset(unsigned slot);
struct backing *backing_new(void);
int backing_destroy(struct backing *b);
int backing_snapshot(struct backing *b, uint8_t out[IMAGE_BYTES]);
void fixture_reference(uint8_t out[IMAGE_BYTES]);
struct gate *gate_open(struct backing *b, enum contract contract);
int gate_close(struct gate *g); /* trusted caller has quiesced calls; may abandon unfenced lease */
int gate_qualify(struct gate *g, struct certificate *out, const struct io_hook *hook);
int gate_begin(struct gate *g, struct certificate cert, const struct write_spec *spec,
               unsigned count, struct lease_token *out);
int gate_write(struct gate *g, struct lease_token lease, unsigned plan_slot,
               const struct io_hook *hook);
int gate_flush(struct gate *g, struct lease_token lease, const struct io_hook *hook);
int gate_publish(struct gate *g, struct lease_token lease);
int gate_revoke(struct gate *g);
int gate_unknown_write(struct gate *g, size_t offset, const uint8_t *bytes,
                       size_t count, const struct io_hook *hook);
struct observation gate_observe(struct gate *g);
void barrier_init(struct barrier *b);
void barrier_wait_entered(struct barrier *b);
void barrier_release(struct barrier *b);
void barrier_destroy(struct barrier *b);

/* Deliberate counterexample and overflow probes confined to the synthetic lab.
 * Neither is a public production operation and neither accepts a device/path. */
int test_violate_normal_contract(struct gate *g, size_t offset, const uint8_t *bytes, size_t count);
int test_near_generation_exhaustion(struct gate *g);
#endif
