import { Injectable, Logger, NotFoundException } from '@nestjs/common';
import { PaymentsRepository } from './payments.repository';

@Injectable()
export class PaymentsService {
  private readonly logger = new Logger(PaymentsService.name);

  constructor(private readonly repo: PaymentsRepository) {}

  async findOne(id: string) {
    const payment = await this.repo.findById(id);
    if (!payment) throw new NotFoundException(`Payment ${id} not found`);
    return payment;
  }

  async refund(id: string) {
    const payment = await this.findOne(id);
    try {
      this.repo.markRefunded(payment.id);
    } catch (err) {
      this.logger.error(`Refund failed for ${id}`, err);
      throw err;
    }
    return { id, status: 'refunded' };
  }
}
