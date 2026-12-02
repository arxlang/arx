#include "irx_arrow_status.h"
// Copyright IRx contributors.
#ifndef IRX_RECORD_BATCH_INTERNAL_H
#define IRX_RECORD_BATCH_INTERNAL_H
#include "irx_record_batch.h"
#include "irx_batch_writer.h"
#include <arrow/type.h>
#include <arrow/status.h>
#include <string>
namespace irx {
// Fixed-width kinds used by the private checked RecordBatch facade.
enum class TemporalValueKind : int32_t { Date, Time, DateTime, Timestamp };
int append_temporal_value(IrxRbBuilder *, int, TemporalValueKind, int64_t);
int get_temporal_value(const IrxRbBatch *, int, int64_t, TemporalValueKind,
                       int64_t *);
int record_batch_error(const std::string &, int code = IRX_ERR_INVALID);
const std::shared_ptr<arrow::Schema> &record_batch_schema(const IrxRbSchema *);
int own_reader(std::shared_ptr<arrow::RecordBatchReader>, IrxRbStreamReader **);
int own_writer(std::shared_ptr<arrow::Schema>, std::shared_ptr<BatchWriter>, IrxRbStreamWriter **);
}
#endif
