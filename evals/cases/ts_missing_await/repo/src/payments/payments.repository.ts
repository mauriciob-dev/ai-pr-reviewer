import { Injectable } from '@nestjs/common';

@Injectable()
export class PaymentsRepository {
  async findById(id: string): Promise<{ id: string; amount: number } | null> {
    return null;
  }

  async markRefunded(id: string): Promise<void> {
    // UPDATE payments SET status = 'refunded' WHERE id = $1
  }
}
