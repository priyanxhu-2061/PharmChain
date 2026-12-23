import { type Contract } from 'fabric-contract-api';
import { MedicineContract } from './medicine';
import { OrganisationContract } from './organisation';
import { RecallContract } from './recall';
import { ShipmentContract } from './shipment';
import { VerificationContract } from './verification';

export const contracts: typeof Contract[] = [OrganisationContract, MedicineContract, ShipmentContract, VerificationContract, RecallContract];
