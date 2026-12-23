import { type Contract } from 'fabric-contract-api';
import { MedicineContract } from './medicine';
import { OrganisationContract } from './organisation';
import { ShipmentContract } from './shipment';

export const contracts: typeof Contract[] = [OrganisationContract, MedicineContract, ShipmentContract];
