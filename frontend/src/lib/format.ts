const number = new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 })

export const finite = (value: number | null | undefined) => typeof value === 'number' && Number.isFinite(value)
export const measure = (value: number | null | undefined, unit = '') => finite(value) ? `${number.format(value!)}${unit}` : '—'
export const readable = (text: string) => text.replaceAll('_', ' ')
