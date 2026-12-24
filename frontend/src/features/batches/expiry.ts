// As the contract counts: in UTC, and the expiry date itself is still good.
export const isExpired = (expiryDate: string) => new Date().toISOString().slice(0, 10) > expiryDate;
