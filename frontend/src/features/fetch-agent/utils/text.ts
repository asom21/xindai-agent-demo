export const countCodePoints = (value: string): number => Array.from(value).length;

export const shouldCollapseMessage = (value: string): boolean =>
  countCodePoints(value) > 220 || value.split(/\r?\n/).length > 5;
