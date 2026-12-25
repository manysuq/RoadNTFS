/* SPDX-License-Identifier: GPL-2.0-only */
#include "../../guest/wofbench-pattern.h"
void wof_bench_fill(unsigned char *out, size_t unit, size_t chunk)
{
	for (size_t i = 0; i < unit; i++)
		out[i] = varied_byte(chunk * unit + i, unit);
}
