import type { DataType } from '../types/pipeline';

const STYLES: Record<DataType, string> = {
  REAL_OBSERVED: 'text-[#34D399] bg-[#10B981]/15 border-[#059669]',
  HISTORICAL: 'text-[#93C5FD] bg-[#3B82F6]/15 border-[#2563EB]',
  MODEL_PREDICTED: 'text-[#22D3EE] bg-[#22D3EE]/15 border-[#0891B2]',
  SIMULATED: 'text-[#FBBF24] bg-[#F59E0B]/15 border-[#D97706]',
  BENCHMARK_CITY: 'text-[#F87171] bg-[#EF4444]/15 border-[#DC2626]',
};

interface Props {
  type: DataType;
}

export function ProvenanceBadge({ type }: Props) {
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded-[4px] border font-mono text-[10px] font-semibold tracking-[0.06em] uppercase whitespace-nowrap ${STYLES[type]}`}
    >
      {type}
    </span>
  );
}
