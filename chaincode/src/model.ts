export type Role = 'REGULATOR' | 'MANUFACTURER' | 'DISTRIBUTOR' | 'PHARMACY';
export type OrgStatus = 'PENDING' | 'APPROVED' | 'SUSPENDED';
export type UnitStatus = 'REGISTERED' | 'IN_TRANSIT' | 'AT_DISTRIBUTOR' | 'AT_PHARMACY' | 'SOLD' | 'REDEEMED';
export type RecallFlag = 'NONE' | 'REQUESTED' | 'RECALLED';

export interface Organisation { mspId: string; role: Role; status: OrgStatus; labelPublicKey: string }
export interface Batch { batchId: string; manufacturerMsp: string; dataHash: string; expiryDate: string; recallStatus: RecallFlag }
export interface Unit { unitId: string; batchId: string; ownerMsp: string; status: UnitStatus; dataHash: string; currentShipmentId: string }
export interface Shipment { shipmentId: string; fromMsp: string; toMsp: string; unitIds: string[]; status: 'OPEN' | 'ACCEPTED' | 'REJECTED' | 'CANCELLED'; reasonHash: string }
export interface Recall { recallId: string; batchId: string; requestedBy: string; reasonHash: string; rejectionReasonHash: string; status: 'OPEN' | 'APPROVED' | 'REJECTED' }

export const REGULATOR_MSP = 'RegulatorMSP';

// Fixed in reviewed code, so no request can claim another role.
export const ROLE_BY_MSP: Record<string, Role> = {
    [REGULATOR_MSP]: 'REGULATOR',
    ManufacturerMSP: 'MANUFACTURER',
    DistributorMSP: 'DISTRIBUTOR',
    PharmacyMSP: 'PHARMACY',
};

// For functions that every approved organisation may call.
export const ALL_ROLES: Role[] = ['REGULATOR', 'MANUFACTURER', 'DISTRIBUTOR', 'PHARMACY'];

// Most units one registration or shipment may hold.
export const MAX_GROUP = 100;
